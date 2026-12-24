"""An import's rows of steps and water, several a day: each is kept and the day is their sum, on the import page, in
one request and in parts, and through import_entries in a chat. A kind that keeps one value a day (a waist) says that
another row of the file took the day, never that Spotter had it. Made-up data; no network; the clock is frozen at the
neighbours' NOW."""

import re

import pytest
from sqlalchemy import select

from app import db, measure_store, services
from app.services import import_file, import_parts, import_undo
from tests.test_import_parts_page import PAGE, batch_of, post, sent, text_of
from tests.test_rebirth_import_batch import asked, imported, preview, undo, waist, weigh, write
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

ON, NEXT = "2026-12-01", "2026-12-02"


def measured(kind, on, value):
    return {"kind": "measurement", "date": on, "measurement_kind": kind, "value": value}


def steps(on, value):
    return measured("steps", on, value)


def water(on, value):
    return measured("water_ml", on, value)


def values(uid, kind="steps") -> dict:
    """{day: value}, as every page and function reads it."""
    with db.new_session() as s:
        return {d.date.isoformat(): d.value for d in measure_store.days(s, uid, kinds=(kind,))}


def events(uid, kind="steps") -> list:
    with db.new_session() as s:
        return [(e.date.isoformat(), e.mode, e.value) for e in s.scalars(select(measure_store.Event).where(
            measure_store.Event.user_id == uid, measure_store.Event.kind == kind,
            measure_store.Event.deleted_at.is_(None)).order_by(measure_store.Event.id))]


@pytest.fixture(params=["at once", "in parts"])
def way(request, monkeypatch):
    if request.param == "in parts":
        monkeypatch.setattr(import_parts, "SMALL_ENTRIES", 0)
    return request.param


def stage(client, *rows) -> int:
    batch = batch_of(post(client, action="stage", rows=sent(*rows)))
    import_parts.run_until_idle()
    return batch


def words(client, batch, review=False) -> str:
    page = client.get(f"{PAGE}?batch={batch}" + ("&review=1" if review else "")).text
    return text_of(re.search(r"<main\b.*?</main>", page, re.S).group(0))


def yes(client, uid, batch) -> None:
    r = post(client, action="confirm", batch=str(batch), version=import_file.view(uid, batch)["version"])
    assert r.status_code == 303, r.text[-500:]
    import_parts.run_until_idle()


def choose(client, uid, batch, choice="file") -> None:
    r = post(client, action="choose", batch=str(batch), version=import_file.view(uid, batch)["version"], scope="all",
             choice=choice)
    assert r.status_code == 303, r.text[-500:]
    import_parts.run_until_idle()


# ---------------------------------------------------------------- the page

def test_the_page_keeps_every_row_and_the_day_is_their_sum(site, way):
    client, _, uid, _ = site
    rows = (steps(ON, 3000), steps(ON, 4000), steps(NEXT, 5000), water(ON, 500), water(ON, 500), water(ON, 250))
    batch = stage(client, *rows)
    said = words(client, batch)
    assert "5 rows of water and steps are added together by day, into 2 days (water on" in said
    assert "Held 0" in said and "falls on days" not in said and "fall on days" not in said
    yes(client, uid, batch)
    assert values(uid) == {ON: 7000, NEXT: 5000} and values(uid, "water_ml") == {ON: 1250}
    assert events(uid) == [(ON, "increment", 3000), (ON, "increment", 4000), (NEXT, "total", 5000)]


def test_the_same_file_again_writes_nothing(site, way):
    client, _, uid, _ = site
    rows = (steps(ON, 3000), steps(ON, 3000), steps(ON, 4000), steps(ON, 0))
    yes(client, uid, stage(client, *rows))
    assert values(uid) == {ON: 10000}
    again = import_file.view(uid, stage(client, *rows))
    assert again["counts"]["duplicate"] == 4 and again["writes"] == 0 and again["clash_days"] == 0


def test_zeros_among_the_rows_never_reset_the_day(site, way):
    client, _, uid, _ = site
    yes(client, uid, stage(client, steps(ON, 0), steps(ON, 3000), steps(ON, 0), steps(ON, 4000), steps(ON, 0),
                           steps(NEXT, 0), steps(NEXT, 0)))
    assert values(uid) == {ON: 7000, NEXT: 0} and len(events(uid)) == 7


def test_a_day_spotter_had_is_held_and_the_files_takes_its_place_as_the_sum(site, way):
    client, _, uid, _ = site
    ok(services.log_measurement(uid, {"kind": "steps", "value": 6000, "date": ON}, "web"))
    batch = stage(client, steps(ON, 3000), steps(ON, 0), steps(ON, 4000))
    view = import_file.view(uid, batch)
    assert view["counts"]["held"] == 3 and view["writes"] == 0 and view["clash_days"] == 1
    said = words(client, batch, review=True)
    assert "Spotter already has entries of this kind on these days" in said and "Added together: 7,000" in said
    choose(client, uid, batch)
    yes(client, uid, batch)
    assert values(uid) == {ON: 7000}
    undo(uid, batch) if way == "at once" else None
    assert way != "at once" or values(uid) == {ON: 6000}


def test_a_day_whose_sum_spotter_has_is_already_there(site, way):
    client, _, uid, _ = site
    ok(services.log_measurement(uid, {"kind": "steps", "value": 7000, "date": ON}, "web"))
    view = import_file.view(uid, stage(client, steps(ON, 3000), steps(ON, 4000)))
    assert view["counts"]["duplicate"] == 2 and view["counts"]["held"] == 0


def test_a_day_that_grew_in_the_file_is_held_and_taken_whole(site, way):
    """The app exports the day again with one row more: the row already imported stays, the new one is the person's
    choice, and with the file's the day is the file's sum. A 0 beside the kept row resets nothing."""
    client, _, uid, _ = site
    yes(client, uid, stage(client, steps(ON, 3000)))
    batch = stage(client, steps(ON, 3000), steps(ON, 4000), steps(ON, 0))
    view = import_file.view(uid, batch)
    assert (view["counts"]["duplicate"], view["counts"]["held"]) == (1, 2)
    choose(client, uid, batch)
    yes(client, uid, batch)
    assert values(uid) == {ON: 7000}


def test_an_undo_takes_every_row_of_the_day_back(site):
    client, _, uid, _ = site
    batch = stage(client, steps(ON, 3000), steps(ON, 4000), steps(ON, 0))
    yes(client, uid, batch)
    done = undo(uid, batch)
    assert len(done["reverted"]) == 3 and values(uid) == {}
    yes(client, uid, stage(client, steps(ON, 3000), steps(ON, 4000), steps(ON, 0)))  # and an import after it writes
    assert values(uid) == {ON: 7000}


def test_a_row_the_person_deleted_never_comes_back(person):
    rows = (steps(ON, 3000), steps(ON, 4000))
    imported(person, *rows)
    with db.new_session() as s:
        gone = s.scalar(select(measure_store.Event.id).where(measure_store.Event.value == 4000))
    ok(services.delete_entry(person, "measurement", gone, "web", revision=1))
    assert ok(preview(person, *rows))["counts"]["measurement"]["already_there"] == 2 and values(person) == {ON: 3000}


def test_a_day_that_adds_up_past_what_a_day_holds_is_refused_with_its_reason(person):
    out = ok(preview(person, steps(ON, 150000), steps(NEXT, 9000), steps(ON, 150000)))
    assert out["counts"]["measurement"] == {"written": 1, "already_there": 0, "day_taken": 0, "failed": 2}
    assert [f["row"] for f in out["failed"]] == [1, 3]
    assert "add up to 300,000, past the 200,000 one day may hold" in out["failed"][0]["message"]


# ---------------------------------------------------------------- a kind with one value a day

def test_a_row_left_out_for_another_row_of_the_file_says_so(site, way):
    client, _, uid, _ = site
    batch = stage(client, waist(ON, 80), waist(ON, 81), weigh(ON, 70))
    view = import_file.view(uid, batch)
    held = next(g for g in view["groups"] if g["key"] == "held")
    assert held["rows"] == 1 and view["clash_days"] == 0 and not view["many"]
    assert held["why"].startswith("Another row of this file has the same day")
    said = words(client, batch, review=True)
    assert "Spotter already ha" not in said and "days Spotter already holds" not in said
    assert "1 row is left out for an earlier row of the same day" in said
    choose(client, uid, batch)  # no entry of Spotter's, so no choice to make: the first stays
    yes(client, uid, batch)
    assert events(uid, "waist") == [(ON, "total", 80)]
    done = words(client, batch)
    assert "0 held on days Spotter already had" in done and "1 left out for another row of the same day" in done


def test_the_files_first_value_takes_a_held_day_and_the_later_one_says_why(site, way):
    client, _, uid, _ = site
    ok(services.log_measurement(uid, {"kind": "waist", "value": 79, "date": ON}, "web"))
    batch = stage(client, waist(ON, 80), waist(ON, 81))
    choose(client, uid, batch)
    assert import_file.view(uid, batch)["writes"] == 1
    yes(client, uid, batch)
    assert events(uid, "waist") == [(ON, "total", 80)]


# ---------------------------------------------------------------- a chat

def test_a_chat_import_adds_the_rows_of_a_day_and_says_so(person):
    rows = (steps(ON, 3000), steps(ON, 4000), steps(NEXT, 100))
    shown = ok(preview(person, *rows))
    assert shown["counts"]["measurement"] == {"written": 3, "already_there": 0, "day_taken": 0, "failed": 0}
    assert "2 rows of steps are added together by day, into 1 day (steps on Tue 1 Dec: 7,000)." in shown["summary"]
    ok(write(person, shown["token"], *rows))
    assert values(person) == {ON: 7000, NEXT: 100}
    assert ok(preview(person, *rows))["row_outcomes"]["already_there"] == 3


def test_a_chat_import_never_says_spotter_had_a_day_the_call_filled(person):
    shown = ok(preview(person, waist(ON, 80), waist(ON, 81)))
    assert shown["day_taken"][0]["by_row"] == 1 and "Spotter already holds" not in shown["summary"]
    assert "1 row is left out for an earlier row of the same day" in shown["summary"]
