"""Stage 9, the owner's rulings after the probes (server side): cancel undoes what a preview's staging did to the
person's exercises, the review says how many held days have their own choice, a corrected file writes after an undo,
two activities with different source ids are two activities, the page's rows carry their own units for the server to
convert, the page is given the account's zone, and the export's apostrophe comes off exactly. Each was written to fail
before its change. Synthetic data only; no network; in-process clients only; the clock is frozen at the neighbours'
NOW. The page side is tests/browser/test_stage9_rulings.py."""

import csv
import io
import json
import re
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import calllog, db, fitness_store, import_store, services
from app import weight_store as store
from app.models import User
from app.services import exercises_own as own_ex, export, import_file, import_undo
from tests.test_rebirth_import_batch import batches, imported, items, run, weigh
from tests.test_rebirth_import_page import PAGE, UNITS, sent, shown, staged, yes
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, session_of, web_client  # noqa: F401 - fixtures

ZORBO = "Zorbo Press One"


def send(*rows, units=None, **extra) -> dict:
    data, why = import_file.posted(json.dumps({"rows": list(rows), "units": UNITS if units is None else units,
                                               "source": None, "left_out": [], "mappings": [], **extra}))
    assert why is None, why
    return data


def session(on, name=ZORBO, kg=60):
    return {"kind": "lift_session", "date": on, "sets": [{"exercise": name, "weight": kg, "reps": 5}]}


def own(name=ZORBO):
    return {"name": name, "kind": "lift", "records": "reps", "linked_to": None}


def own_names(uid) -> dict:
    return {e["name"]: e["hidden"] for e in own_ex.listing(uid)["exercises"]}


def names(uid) -> dict:
    return {n["words"]: n["exercise"] for n in own_ex.listing(uid)["names"]}


def stage(uid, data) -> int:
    return ok(import_file.stage(uid, data))["batch"]


def cardio(uid) -> list:
    Cardio = fitness_store.cardio_model()
    with db.new_session() as s:
        return sorted((str(c.date), c.minutes, c.distance_km) for c in s.scalars(
            select(Cardio).where(Cardio.user_id == uid, Cardio.deleted_at.is_(None))))


# ---------------------------------------------------------------- 1. cancel means cancel

def test_cancel_takes_away_the_own_exercise_and_the_name_the_preview_made(person):
    batch = stage(person, send(session("2026-12-14"), own=[own()],
                               aliases=[{"words": "Squatto", "exercise": "Back Squat"}]))
    assert own_names(person) == {ZORBO: False} and names(person) == {"Squatto": "Back Squat"}
    ok(import_file.cancel(person, batch))
    assert own_names(person) == {} and names(person) == {}
    assert batches(person) == [(batch, "cancelled")]


def test_cancel_points_a_name_the_preview_moved_back_where_it_pointed(person):
    ok(own_ex.alias(person, "Benchy", "Bench Press", "web"))
    batch = stage(person, send(weigh("2026-12-14", 80), aliases=[{"words": "Benchy", "exercise": "Back Squat"}]))
    assert names(person) == {"Benchy": "Back Squat"}
    ok(import_file.cancel(person, batch))
    assert names(person) == {"Benchy": "Bench Press"}


def test_cancel_leaves_an_own_exercise_the_person_already_had(person):
    ok(own_ex.create(person, ZORBO, "reps", None, "web"))
    batch = stage(person, send(session("2026-12-14"), own=[own()]))
    ok(import_file.cancel(person, batch))
    assert own_names(person) == {ZORBO: False}


def test_cancel_leaves_an_own_exercise_an_entry_now_uses(person):
    batch = stage(person, send(session("2026-12-14"), own=[own()]))
    ok(services.log_lifts(person, {"date": "2026-12-15", "sets": [
        {"exercise": ZORBO, "exact": True, "weight_kg": 60, "reps": 5}]}, "web"))
    ok(import_file.cancel(person, batch))
    assert own_names(person) == {ZORBO: False}


def test_cancel_hides_again_an_own_exercise_the_preview_brought_back(person):
    made = ok(own_ex.create(person, ZORBO, "reps", None, "web"))["exercise"]
    ok(services.log_lifts(person, {"date": "2026-12-10", "sets": [
        {"exercise": ZORBO, "exact": True, "weight_kg": 60, "reps": 5}]}, "web"))
    ok(own_ex.hide(person, made["id"], "web"))
    batch = stage(person, send(session("2026-12-14"), own=[own()]))
    assert own_names(person) == {ZORBO: False}
    ok(import_file.cancel(person, batch))
    assert own_names(person) == {ZORBO: True}


def test_an_own_exercise_another_preview_uses_stays_until_that_one_ends_too(person):
    first = stage(person, send(session("2026-12-14"), own=[own()]))
    second = stage(person, send(session("2026-12-15", kg=70), own=[own()]))
    ok(import_file.cancel(person, first))
    assert own_names(person) == {ZORBO: False}  # the second preview's rows name it
    ok(import_file.cancel(person, second))
    assert own_names(person) == {}


def test_a_preview_that_ends_takes_away_what_it_made_when_the_sweep_clears_it(person, switched, monkeypatch):
    _, clock = switched
    ok(own_ex.alias(person, "Benchy", "Bench Press", "web"))
    stage(person, send(session("2026-12-14"), own=[own()], aliases=[{"words": "Benchy", "exercise": "Back Squat"},
                                                                    {"words": "Squatto", "exercise": "Back Squat"}]))
    clock[0] = NOW + timedelta(hours=24, minutes=1)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    calllog.sweep()
    assert own_names(person) == {} and names(person) == {"Benchy": "Bench Press"}


def test_a_yes_keeps_what_the_preview_made(person):
    batch = stage(person, send(session("2026-12-14"), own=[own()],
                               aliases=[{"words": "Squatto", "exercise": "Back Squat"}]))
    ok(yes(person, batch))
    ok(import_file.cancel(person, batch))  # a published batch: nothing to cancel
    assert own_names(person) == {ZORBO: False} and names(person) == {"Squatto": "Back Squat"}


def test_the_preview_says_what_cancel_does_to_the_exercises_it_made(site):
    client, _, uid, _ = site
    batch = stage(uid, send(session("2026-12-14"), own=[own()]))
    page = " ".join(client.get(f"{PAGE}?batch={batch}").text.split())
    assert "stay even if you do not import" not in page
    assert "If you cancel, or this preview ends, the ones made for it are taken away again." in page


# ---------------------------------------------------------------- 2. more than 60 held days

def test_the_review_says_before_the_choice_how_many_days_have_their_own_choice(site):
    client, _, uid, _ = site
    days = [f"2026-10-{d:02d}" for d in range(1, 32)] + [f"2026-11-{d:02d}" for d in range(1, 31)]
    imported(uid, *[weigh(d, 80) for d in days])
    batch = staged(uid, *[weigh(d, 80.5) for d in days])
    review = " ".join(client.get(f"{PAGE}?batch={batch}&review=1").text.split())
    said = ("60 days are listed below, each with its own choice. 1 more day is not listed: only the choice for "
            "every day covers it.")
    assert said in review
    assert review.index(said) < review.index('name="scope" value="all"')


# ---------------------------------------------------------------- 3. a corrected file after an undo

def test_a_corrected_sourced_row_writes_after_its_import_is_undone(person):
    imported(person, {**run("2026-12-14", 30), "source": {"id": "s1"}}, source="strava")
    first = batches(person)[-1][0]
    assert ok(import_undo.confirm(person, first, ok(import_undo.preview(person, first))["code"]))
    again = staged(person, {**run("2026-12-14", 30), "distance": 8.05, "source": {"id": "s1"}}, source="strava")
    view = shown(person, again)
    assert {g["key"]: g["rows"] for g in view["groups"]}["ready"] == 1 and view["writes"] == 1
    ok(yes(person, again))
    assert cardio(person) == [("2026-12-14", 30.0, 8.05)]


# ---------------------------------------------------------------- 6. two activities, two source ids

def test_two_runs_with_the_same_numbers_and_other_source_ids_are_both_kept(person):
    batch = staged(person, {**run("2026-12-14"), "source": {"id": "a"}}, {**run("2026-12-14"), "source": {"id": "b"}},
                   source="strava")
    assert shown(person, batch)["writes"] == 2
    ok(yes(person, batch))
    later = staged(person, {**run("2026-12-14"), "source": {"id": "c"}}, source="strava")
    assert shown(person, later)["writes"] == 1
    ok(yes(person, later))
    assert len(cardio(person)) == 3


def test_the_same_numbers_with_the_same_source_id_or_none_stay_a_duplicate(person):
    imported(person, {**run("2026-12-14"), "source": {"id": "a"}}, source="strava")
    imported(person, run("2026-12-15"))
    same = staged(person, {**run("2026-12-14"), "source": {"id": "a"}}, source="strava")
    plain = staged(person, run("2026-12-15"))
    for batch in (same, plain):
        assert {g["key"]: g["rows"] for g in shown(person, batch)["groups"]}["duplicate"] == 1
    assert len(cardio(person)) == 2


# ---------------------------------------------------------------- 7. units converted on the server

def test_a_row_carries_its_files_unit_as_written_and_the_server_converts_it_once(person):
    lifted = {**session("2026-12-14", "Bench Press", 100)}
    weighed = {**weigh("2026-12-14", 176.4), "units": {"weight_unit": "lb"}}
    batch = stage(person, send(lifted, weighed))
    view = shown(person, batch)
    assert "weights in kg and lb" in view["units"], view["units"]
    ok(yes(person, batch))
    with db.new_session() as s:
        kg = [round(w.kg, 2) for w in s.scalars(select(store.Weight).where(store.Weight.user_id == person))]
        Session, Set = fitness_store.lifts()
        bench = [x.weight_kg for x in s.scalars(select(Set).where(Set.user_id == person))]
    assert kg == [80.01] and bench == [100]


def test_a_set_may_carry_its_own_unit_and_a_row_with_its_own_unit_needs_none_from_the_send(person):
    lifted = {"kind": "lift_session", "date": "2026-12-14", "units": {"weight_unit": "lb"},
              "sets": [{"exercise": "Bench Press", "weight": 220.5, "reps": 5},
                       {"exercise": "Bench Press", "weight": 100, "reps": 5, "units": {"weight_unit": "kg"}}]}
    batch = stage(person, send(lifted, units={}))
    ok(yes(person, batch))
    with db.new_session() as s:
        _, Set = fitness_store.lifts()
        got = sorted(round(x.weight_kg, 2) for x in s.scalars(select(Set).where(Set.user_id == person)))
    assert got == [100, 100.02]


def test_a_rows_unit_spotter_does_not_take_is_refused_in_words(person):
    out = import_file.stage(person, send({**weigh("2026-12-14", 80), "units": {"weight_unit": "stone"}}))
    view = shown(person, out["batch"]) if "batch" in out else None
    said = out.get("message", "") if view is None else " ".join(
        e for g in view["groups"] if g["key"] == "invalid" for e in g["examples"])
    assert "stone" in said and "is not a unit Spotter takes" in said


def test_the_chat_import_takes_no_unit_on_a_row(person):
    out = services.import_entries(person, {"rows": [{**weigh("2026-12-14", 80), "units": {"weight_unit": "lb"}}],
                                           "dry_run": True, "weight_unit": "kg"}, "claude")
    assert out["row_outcomes"]["failed"] == 1 and "'units' is not a field" in out["failed"][0]["message"]


# ---------------------------------------------------------------- 4. a file left unmapped is never a shape

def test_a_shape_the_person_left_out_is_never_recorded(person):
    shape = {"file_kind": "csv", "headers": ["Athlete ID", "First Name", "Date Followed"], "kind": "none",
             "fields": ["source_id", "skip", "date"]}
    data = send(weigh("2026-12-14", 80), shapes=[shape])
    assert data["shapes"] == []


# ---------------------------------------------------------------- 8. the account's zone on the page

def test_the_page_carries_the_accounts_zone(site):
    client, _, uid, _ = site
    ok(services.update_settings(uid, {"time_zone": "Asia/Kolkata"}, "web"))
    assert import_file.page_data(uid)["zone"] == "Asia/Kolkata"
    page = client.get(PAGE).text
    embedded = json.loads(re.search(r'<script type="application/json" id="import-names">(.*?)</script>', page).group(1))
    assert embedded["zone"] == "Asia/Kolkata"


# ---------------------------------------------------------------- 9. the export's apostrophe, exactly reversible

@pytest.mark.parametrize("notes, cell", [("=x", "'=x"), ("'=x", "''=x"), ("'x", "''x"), ("x'", "x'")])
def test_the_export_puts_an_apostrophe_before_a_text_that_starts_with_one(person, notes, cell):
    ok(services.log_lifts(person, {"date": "2026-12-14", "notes": notes, "sets": [
        {"exercise": "Back Squat", "exact": True, "weight_kg": 100, "reps": 5}]}, "web"))
    files = ok(export.export_data(person))["files"]
    assert table(files["lift_sessions.csv"])[-1]["notes"] == cell


def test_the_legacy_export_keeps_a_leading_apostrophe_as_it_was(person):
    with db.session_scope() as s:
        s.get(User, person).name = "'Ada"
    assert table(ok(export.export_data(person, legacy=True))["files"]["account.csv"])[0]["name"] == "'Ada"
    assert table(ok(export.export_data(person))["files"]["account.csv"])[0]["name"] == "''Ada"


def table(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
