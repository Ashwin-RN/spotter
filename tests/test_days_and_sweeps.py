"""A day's total and the id beside it, the clean-ups of the switched stores, the one mode an assistant's weigh-in takes,
what the guide says of old rows, and when a kcal is the person's own. Synthetic data only; no network; in-process
clients only."""

import logging
from datetime import timedelta

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import OperationalError

from app import calllog, db, fitness_store, measure_store, memory_store, services, weight_store
from app.models import User
from app.services import compare, entries, import_file, memory, weight
from tests.test_nulls_and_repeats import ask  # noqa: F401 - a fixture
from tests.test_rebirth_memory import DAY, NOW, choose, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

TODAY = DAY.isoformat()


# ---------------------------------------------------------------- a day's total

def rows_of(answer) -> list[dict]:
    return [dict(zip(answer["columns"], row)) for row in ok(answer)["rows"]]


def data(uid, area="measurements", **sent):
    return services.get_data(uid, {"area": area, **sent})


@pytest.fixture
def west(person, switched, monkeypatch):
    """Steps dated the 18th in Auckland, then the person is in Los Angeles, where it is still the 17th."""
    _, clock = switched
    ok(services.update_settings(person, {"time_zone": "Pacific/Auckland"}, "web"))  # 01:00 on the 18th
    ok(services.log_measurement(person, {"kind": "steps", "value": 8000}, "claude"))
    ok(services.log_measurement(person, {"kind": "waist", "value": 84}, "claude"))
    ok(services.update_settings(person, {"time_zone": "America/Los_Angeles"}, "web"))  # 04:00 on the 17th
    return person


def test_every_reader_gives_one_total_a_day_after_a_time_zone_change(west):
    out = ok(services.log_measurement(west, {"kind": "steps", "value": 3000}, "claude"))
    assert out["day"] == {"date": TODAY, "value": 3000, "events": 2}
    assert out["recent"] == [{"date": TODAY, "value": 3000}]
    [row] = [r for r in rows_of(data(west)) if r["kind"] == "steps"]
    assert (row["date"], row["value"], row["id"]) == (TODAY, 3000, out["id"])
    summed = ok(data(west, filters={"kind": "steps"}, totals={"value": ["sum", "avg"]}))
    assert summed["totals"]["values"] == [3000, None]
    [day] = [r for r in rows_of(data(west, "days")) if r["date"] == TODAY]
    assert day["measurements"] == 2  # steps and the waist, not three
    with db.new_session() as s:
        user = s.get(User, west)
        [held] = compare.rows(s, user, "steps", None, DAY, today=DAY)
        assert held["value"] == 3000
    added = ok(services.log_measurement(west, {"kind": "steps", "value": 500, "mode": "increment"}, "claude"))
    assert added["day"]["value"] == 3500 and "total is 3,500" in added["summary"]


def test_an_amount_added_after_the_change_goes_on_the_total_every_reader_has(west):
    out = ok(services.log_measurement(west, {"kind": "steps", "value": 500, "mode": "increment"}, "claude"))
    assert out["day"]["value"] == 8500
    assert [r["value"] for r in rows_of(data(west)) if r["kind"] == "steps"] == [8500]
    past = services.log_measurement(west, {"kind": "steps", "value": 195_000, "mode": "increment"}, "claude")
    assert past["error"] == "invalid_field"  # the range is of the total that is read
    gone = ok(entries.delete_entry(west, "measurement", out["id"], "web"))
    assert gone["deleted"] is True
    assert ok(entries.restore_entry(west, "measurement", out["id"], "web"))["day"]["value"] == 8500


def test_a_day_that_is_not_today_is_as_it_was(west):
    before = (DAY - timedelta(days=3)).isoformat()
    ok(services.log_measurement(west, {"kind": "steps", "value": 1000, "date": before}, "claude"))
    out = ok(services.log_measurement(west, {"kind": "steps", "value": 200, "date": before, "mode": "increment"}, "claude"))
    assert out["day"] == {"date": before, "value": 1200, "events": 2}


def test_a_one_a_day_kind_is_replaced_on_its_own_date_alone(west):
    out = ok(services.log_measurement(west, {"kind": "waist", "value": 83}, "claude"))
    assert out["replaced"] is None and out["day"]["value"] == 83
    assert [r["value"] for r in rows_of(data(west)) if r["kind"] == "waist"] == [83]


def test_the_id_beside_a_total_says_what_it_edits(person):
    ok(services.log_measurement(person, {"kind": "water_ml", "value": 300, "mode": "increment"}, "claude"))
    ok(services.log_measurement(person, {"kind": "water_ml", "value": 200, "mode": "increment"}, "claude"))
    [area] = [a for a in services.what_is_logged(person)["areas"] if a["area"] == "measurements"]
    said = {f[0]: f for f in area["fields"]}
    assert "changes that entry alone, never the day's total" in said["id"][1] and "get_log" in said["id"][1]
    assert said["value"][3] == "derived" and "several entries" in area["meaning"]
    [row] = rows_of(data(person))
    [line] = ok(services.get_log(person, date=TODAY))["days"][0]["measurements"]
    assert row["id"] == line["events"][-1]["id"] and [e["value"] for e in line["events"]] == [300, 200]  # as it says


@pytest.mark.old_side
def test_the_old_tables_words_are_as_they_were(make_user):
    [area] = [a for a in services.what_is_logged(make_user().id)["areas"] if a["area"] == "measurements"]
    said = {f[0]: f for f in area["fields"]}
    assert said["id"][1] == "The measurement's id, for edit_entry with kind measurement." and said["value"][3] == "stored"


# ---------------------------------------------------------------- the clean-ups of the switched stores

LATER = timedelta(days=calllog.VERSION_DAYS + 1)
VERSIONS = {"weight_revision": weight_store.history, "measurement_revision": measure_store.history,
            "fitness_revision": fitness_store.revisions, "memory_revision": memory_store.revisions}
SWEPT = {**VERSIONS, "fitness_receipt": weight_store.receipts, "weight_proposal": weight_store.pending}


def counts() -> dict:
    with db.new_session() as s:
        return {name: s.scalar(select(func.count()).select_from(table)) for name, table in SWEPT.items()}


@pytest.fixture
def aged(person, switched, monkeypatch):
    """Three or more old rows in every table the hourly group clears, and the clock past every one's end."""
    _, clock = switched
    choose(person, True, True)
    weigh = ok(services.log_bodyweight(person, {"kg": 80}, "web"))["id"]
    waist = ok(services.log_measurement(person, {"kind": "waist", "value": 84}, "web"))["id"]
    run_id = ok(services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 30}, "web"))["id"]
    note = ok(memory.save(person, {"text": "Sore knee", "kind": "constraint", "subject": "body"}, "web"))["note"]
    for n in range(1, 4):
        ok(entries.edit_entry(person, "bodyweight", weigh, {"kg": 80 + n / 10}, "web"))
        ok(entries.edit_entry(person, "measurement", waist, {"value": 84 + n}, "web"))
        ok(entries.edit_entry(person, "cardio_entry", run_id, {"minutes": 30 + n}, "web"))
        note = ok(memory.edit(person, note["id"], {"text": f"Sore knee {n}", "revision": note["revision"]}, "web"))["after"]
        out = weight.atomic(person, "log", f"asks-key-{n:04d}", {"n": n}, lambda: services.log_bodyweight(
            person, {"kg": 120 + 3 * n, "mode": "reading"}, "claude"))
        assert out["error"] == "ask_first"
    held = counts()
    assert all(n >= 3 for name, n in held.items() if name != "weight_proposal") and held["weight_proposal"], held
    clock[0] += LATER
    monkeypatch.setattr(calllog, "_swept", clock[0])
    monkeypatch.setattr(calllog, "_swept_keys", None)
    return clock


def broken(*tables):
    """The statements that write these tables fail, with words no log may hold."""
    def fail(conn, cursor, statement, parameters, context, executemany):
        if any(statement.startswith((f"DELETE FROM {table} ", f"UPDATE {table} ")) for table in tables):
            raise OperationalError("DELETE", {}, Exception("secret words"))

    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", fail)
    return lambda: event.remove(engine, "before_cursor_execute", fail)


def test_the_hourly_clean_up_clears_every_switched_table(aged):
    calllog.sweep()
    assert counts() == dict.fromkeys(SWEPT, 0)
    assert calllog._swept_keys == aged[0] and calllog._retry_keys is None


@pytest.mark.parametrize("table", [*SWEPT, "imports"])
def test_a_clean_up_that_fails_costs_no_other_its_turn(aged, monkeypatch, caplog, table):
    if table == "imports":
        monkeypatch.setattr(import_file, "end_expired", lambda: (_ for _ in ()).throw(ValueError("secret words")))
        undo = lambda: None  # noqa: E731
    else:
        undo = broken(table)
    with caplog.at_level(logging.WARNING, logger="spotter.calllog"):
        try:
            calllog.sweep()
        finally:
            undo()
    left = {name for name, n in counts().items() if n}
    assert left == ({table} if table != "imports" else set())
    said = [r.getMessage() for r in caplog.records if r.name == "spotter.calllog"]
    kind = "ValueError" if table == "imports" else "OperationalError"
    assert said and all(line.endswith(f"could not be swept: {kind}") for line in said)
    assert "secret words" not in caplog.text
    assert calllog._swept_keys is None and calllog._retry_keys == aged[0] + timedelta(minutes=10)


def test_the_switched_clean_ups_go_in_batches_with_a_cap(aged, monkeypatch):
    monkeypatch.setattr(calllog, "SWEEP_BATCH", 1)
    monkeypatch.setattr(calllog, "SWEEP_BATCHES", 2)
    before, gone = counts(), []

    def after(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("DELETE FROM ") and statement.split()[2] in SWEPT:
            gone.append((statement.split()[2], cursor.rowcount))

    engine = db.get_engine()
    event.listen(engine, "after_cursor_execute", after)
    try:
        calllog.sweep()
    finally:
        event.remove(engine, "after_cursor_execute", after)
    assert max(n for _, n in gone) == 1
    assert counts() == {name: max(0, n - 2) for name, n in before.items()}  # the cap: the rest waits
    assert calllog._retry_keys == aged[0] + timedelta(minutes=10)
    monkeypatch.setattr(calllog, "SWEEP_BATCHES", 50)
    aged[0] += timedelta(minutes=10)
    calllog.sweep()
    assert counts() == dict.fromkeys(SWEPT, 0) and calllog._retry_keys is None


def test_ended_questions_are_closed_in_batches_and_their_receipts_kept(aged, monkeypatch):
    aged[0] = NOW + timedelta(hours=1)  # past the questions' time, not the receipts'
    monkeypatch.setattr(calllog, "SWEEP_BATCH", 1)
    c = weight_store.receipts.c
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(weight_store.receipts).where(c.proposal.is_not(None)))
    calllog.sweep()
    with db.new_session() as s:
        rows = s.execute(select(c.proposal, c.answer).where(c.key != "")).all()
    assert len(rows) >= 3 and all(row.proposal is None for row in rows)


# ---------------------------------------------------------------- an assistant's weigh-in replaces none

@pytest.mark.parametrize("details", [{"mode": "legacy"}, {"mode": ""}, {"mode": None}, {"action": ""}, {"proposal": ""},
                                     {"mode": "", "action": "", "proposal": ""}, {"mode": "Legacy"}, {"mode": "replace"}])
def test_a_weigh_in_by_an_assistant_never_takes_the_place_of_another(ask, details):
    first = ok(ask("log", kind="bodyweight", details={"kg": 80}))
    out = ask("log", kind="bodyweight", details={"kg": 81, **details})
    said = (details.get("mode") or "").casefold()
    if said:
        assert out["error"] == "invalid_field", out
    else:
        assert ok(out)["replaced"] is None
    kept = entries.get_entry(ask.uid, "bodyweight", first["id"])
    assert "error" not in kept
    with db.new_session() as s:
        rows = s.execute(select(weight_store.Weight.kg, weight_store.Weight.deleted_at).order_by(weight_store.Weight.id)).all()
    assert [tuple(r) for r in rows] == [(80, None)] + ([] if said else [(81, None)])


def test_the_codes_own_callers_keep_the_replacing_mode(person):
    ok(services.log_bodyweight(person, {"kg": 80}, "web"))
    out = ok(services.log_bodyweight(person, {"kg": 81, "mode": "legacy"}, "web"))
    assert out["replaced"]["kg"] == 80
    assert ok(services.log_bodyweight(person, {"kg": 82}, "web"))["replaced"]["kg"] == 81


# ---------------------------------------------------------------- what an assistant is told of old rows and of a kcal

def test_the_guide_and_the_import_agree_on_old_rows(ask):
    from app.config import ROOT
    words = " ".join((ROOT / "docs" / "can-and-cant-switched.md").read_text(encoding="utf-8").split())
    assert "2 years old are left out" not in words and "none is left out for its age" in words
    old = (DAY - timedelta(days=5 * 365)).isoformat()
    sent = {"rows": [{"kind": "cardio_entry", "date": old, "exercise": "Outdoor Run", "minutes": 30},
                     {"kind": "measurement", "date": old, "measurement_kind": "waist", "value": 84},
                     {"kind": "food_entry", "date": old, "entries": [{"description": "Rice", "kcal": 200, "meal": "lunch"}]},
                     {"kind": "lift_session", "date": old, "sets": [{"exercise": "Back Squat", "weight": 60, "reps": 5}]},
                     {"kind": "bodyweight", "date": old, "weight": 80}],
            "weight_unit": "kg", "distance_unit": "km", "length_unit": "cm"}
    seen = ok(ask("import_entries", **sent, dry_run=True))
    done = ok(ask("import_entries", **sent, dry_run=False, token=seen["token"]))
    assert done["row_outcomes"]["written"] == 5 and done["row_outcomes"]["failed"] == 0


def test_a_kcal_becomes_the_persons_own_when_it_changes_or_confirms_an_estimate(ask):
    roti = ok(ask("save_food", name="Roti", serving_label="1 roti", kcal_per_serving=100))
    food_id = roti.get("id") or roti["food"]["id"]
    out = ok(ask("log", kind="food", details={"entries": [
        {"saved_food_id": food_id, "servings": 2}, {"description": "Soup", "kcal": 150, "estimated": True, "portion": "1 bowl"}]}))
    saved, guess = out["ids"]

    def edit(entry, kcal):
        now = entries.get_entry(ask.uid, "food_entry", entry)["entry"]
        ok(ask("edit_entry", kind="food", entry_id=entry, revision=now["revision"], kcal=kcal))
        return entries.get_entry(ask.uid, "food_entry", entry)["entry"]["source"]

    assert edit(saved, 200) == "saved_food" and edit(guess, 150) == "you_said"
    assert edit(saved, 210) == "you_said"
