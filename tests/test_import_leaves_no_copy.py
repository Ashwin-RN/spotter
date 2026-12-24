"""An import that has ended leaves no copy of the file's rows behind (the owner's word, 2026-12-23): what it wrote is in
the person's entries, what it did not write is in the person's file. Each way an import can end is run, and every text of
every import table, and of the table a preview waits in, is searched for the values the file held, so a table or a
column added later is searched too. The answer a write key keeps for a day is not looked at: the privacy page names it. Synthetic data; SQLite files of the test's own; no network."""

import json
from datetime import timedelta

import pytest
from sqlalchemy import String, Text, func, select

from app import calllog, db, import_store, services
from app.models import Base
from app.services import import_parts
from tests.test_import_parts_joined import (  # noqa: F401 - some are fixtures
    accepted_file, chat, confirm, live, mixed, ok, on, person, post, seam, site, stage, status, stop_by_page, switched,
    the_run, turns, web_client, weigh_ins, words)

# What the file holds and no count, id, date or hash of Spotter's own can: a food, a lift's weight, a weigh-in, and a
# weigh-in too heavy to take, which the preview quotes.
MARKS = ("Zorbo stew", "137.5", "91.37", "913.7")


def marked(first=0, plain=2_500) -> list[dict]:
    """A file of a day of each kind that carries a mark, and plain weigh-ins: 2,500 are enough to be written in parts."""
    return [
        {"kind": "food_entry", "date": on(first + 1), "entries": [
            {"description": "Zorbo stew", "kcal": 4321, "meal": "lunch"}]},
        {"kind": "lift_session", "date": on(first + 2), "sets": [{"exercise": "Back Squat", "weight": 137.5, "reps": 5}]},
        {"kind": "bodyweight", "date": on(first + 3), "weight": 91.37},
        {"kind": "bodyweight", "date": on(first + 4), "weight": 913.7},
        *weigh_ins(plain, first=first + 5)]


def copies(uid) -> dict[str, set[str]]:
    """{table.column: the marks found in it}, over every text column of every import table."""
    found: dict[str, set[str]] = {}
    with db.new_session() as s:
        for table in Base.metadata.sorted_tables:
            if not table.name.startswith(("import_", "weight_proposal")) or "user_id" not in table.c:
                continue
            for column in table.c:
                if isinstance(column.type, (String, Text)):
                    for text in s.scalars(select(column).where(table.c.user_id == uid, column.is_not(None))):
                        for mark in MARKS:
                            if mark in text:
                                found.setdefault(f"{table.name}.{column.name}", set()).add(mark)
    return found


def written(site) -> tuple:
    client, _, uid, _ = site
    batch = accepted_file(client, uid, marked())
    assert copies(uid) == {"import_part.payload": set(MARKS[:3])}  # to write, and found where it is; the preview is gone
    return client, uid, batch


def test_an_import_that_is_written_leaves_no_copy(site):
    client, uid, batch = written(site)
    turns()
    assert the_run(uid, batch)["state"] == "done" and live(uid)["bodyweight"] == 2_501
    assert copies(uid) == {}
    stop_by_page(client, uid, batch)  # and its undo reads none
    turns()
    assert status(uid, batch) == "undone" and live(uid)["bodyweight"] == 0
    assert copies(uid) == {}


def test_a_part_that_is_written_drops_its_rows_and_one_still_to_write_keeps_them(site):
    _, uid, batch = written(site)
    assert import_parts.run_once()
    with db.new_session() as s:
        Part = import_store.Part
        parts = list(s.execute(select(Part.state, Part.payload).where(Part.batch_id == batch).order_by(Part.number)))
    assert {state for state, _ in parts} == {"done", "todo"}
    for state, payload in parts:
        assert bool(json.loads(payload).get("units")) == (state == "todo"), state


@pytest.mark.parametrize("turned", [0, 1], ids=["before the first part", "after the first part"])
def test_an_import_that_is_stopped_leaves_no_copy(site, turned):
    client, uid, batch = written(site)
    for _ in range(turned):
        assert import_parts.run_once()
    stop_by_page(client, uid, batch)
    turns()
    assert the_run(uid, batch)["state"] == "stopped" and live(uid)["bodyweight"] == 0
    assert copies(uid) == {}


def test_the_packed_rows_of_a_large_file_go_when_it_is_accepted_cancelled_or_left(site, monkeypatch):
    """A large file's rows wait packed (import_rows), where a search for its words finds nothing."""
    client, _, uid, _ = site
    Rows = import_store.Rows

    def packed():
        with db.new_session() as s:
            return s.scalar(select(func.count()).select_from(Rows).where(Rows.user_id == uid))

    batch = stage(client, marked())
    assert packed()
    post(client, action="cancel", batch=str(batch))
    turns()
    assert not packed()
    batch = accepted_file(client, uid, marked())
    assert not packed()
    turns()
    assert the_run(uid, batch)["state"] == "done" and not packed()
    stage(client, marked(first=3_000))
    assert packed()
    site[3][0] += timedelta(hours=25)
    monkeypatch.setattr(calllog, "_swept_keys", None)  # due, whatever another test's sweep left in this process
    calllog.sweep()
    assert not packed()


@pytest.mark.parametrize("by", ["the person", "the 30 days"])
def test_a_day_left_for_the_person_keeps_its_rows_until_it_is_settled_and_none_after(site, by):
    """The page still says how many rows were not written: that needs their numbers in the file, not their values."""
    client, uid, batch = written(site)
    ok(services.log_bodyweight(uid, {"kg": 70.5, "date": on(3)}, "web"))  # a day the plan saw empty
    turns()
    assert the_run(uid, batch)["review_parts"] == 1
    assert copies(uid) == {"import_part.payload": {"91.37"}}  # the one day still to look at, and nothing else
    if by == "the person":
        with db.new_session() as s:
            number = s.scalar(select(import_store.Part.number).where(import_store.Part.state == "review"))
        post(client, action="keep", batch=str(batch), part=str(number))
    else:
        site[3][0] += timedelta(days=import_parts.REVIEW_DAYS, minutes=2)
        turns()
    assert the_run(uid, batch)["review_parts"] == 0
    assert copies(uid) == {}
    with db.new_session() as s:
        kept = json.loads(s.scalar(select(import_store.Part.payload).where(import_store.Part.state == "kept")))
    assert [set(unit) for unit in kept["units"]] == [{"k"}]
    assert "1 row" in words(client, batch)


@pytest.mark.parametrize("end", ["written", "cancelled", "left"])
def test_a_small_import_from_the_page_leaves_no_copy(site, end):
    client, _, uid, clock = site
    batch = stage(client, marked(plain=3))
    assert {mark for marks in copies(uid).values() for mark in marks} == set(MARKS)
    if end == "written":
        confirm(client, uid, batch)
        assert live(uid)["bodyweight"] == 4
    elif end == "cancelled":
        post(client, action="cancel", batch=str(batch))
    else:
        clock[0] += timedelta(hours=25)
        calllog.sweep()
    assert copies(uid) == {}


def test_an_assistants_import_leaves_no_copy(site):
    client, auth, uid, _ = site
    shown = chat(client, auth, marked(plain=3)[:3], dry_run=True)
    assert "token" in shown, shown
    ok(chat(client, auth, marked(plain=3)[:3], dry_run=False, token=shown["token"]))
    assert live(uid)["bodyweight"] == 1 and copies(uid) == {}
