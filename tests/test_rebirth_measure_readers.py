"""The readers of measurements on the switched store (Stage 3): get_data, goals, the timeline, the owner's counts, the
export and the import. Each takes the day's value from measure_store.days, never from the old table and never by
summing raw events; counts of entries count the live events. Nothing here reaches another account's events."""

import csv
import io
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app import config, db, measure_store, services, weight_store
from app.models import IMPORTED, Measurement
from app.services import context_timeline, export
from tests.conftest import settings
from tests.test_rebirth_measures import (DAY, FLOOR, YESTERDAY, _migrated, drink, measure, person,  # noqa: F401
                                         switched)

EVENT_COLUMNS = ["id", "date", "kind", "mode", "value", "unit", "original_value", "original_unit", "occurred_at",
                 "original_time", "zone", "logged_by", "revision", "created_at", "updated_at", "deleted_at"]
DAILY_COLUMNS = [c.name for c in Measurement.__table__.columns if c.name not in export.LEFT_OUT]


def plan_day(uid):
    """The plan's own water day: 500 and 250 drunk, a stated total of 900, then 100 more. The day's value is 1,000."""
    drink(uid, 500)
    drink(uid, 250)
    measure(uid, "water_ml", 900, mode="total")
    return drink(uid, 100)["id"]


def rows_of(answer):
    return [dict(zip(answer["columns"], row)) for row in answer["rows"]]


def table(text):
    return list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))


def events(uid):
    with db.session_scope() as s:
        return [(e.kind, e.mode, e.value, e.logged_by, e.original_value, e.original_unit)
                for e in s.scalars(select(measure_store.Event).where(measure_store.Event.user_id == uid)
                                   .order_by(measure_store.Event.id))]


# ---------------------------------------------------------------- 1. get_data

def test_get_data_gives_one_row_a_kind_and_day_with_the_days_value(person, make_user):
    other = make_user(time_zone="UTC").id
    drink(other, 700)
    last = plan_day(person)
    measure(person, "waist", 84)
    measure(person, "waist", 83)  # replaces the 84: one a day
    answer = services.get_data(person, {"area": "measurements"})
    found = sorted((r["kind"], r["value"], r["id"]) for r in rows_of(answer))
    waist = [r for r in rows_of(answer) if r["kind"] == "waist"][0]
    assert found == [("waist", 83, waist["id"]), ("water_ml", 1000, last)]  # id: the event that decided the day
    for total in ("sum", "per_day"):
        out = services.get_data(person, {"area": "measurements", "filters": {"kind": "water_ml"},
                                         "totals": {"value": [total]}})
        assert "error" not in out and out["totals"]["values"] == [1000], (total, out)


def test_the_days_area_counts_one_a_kind_a_day(person):
    plan_day(person)
    measure(person, "steps", 4000)
    answer = services.get_data(person, {"area": "days"})
    (today,) = [r for r in rows_of(answer) if r["date"] == DAY]
    assert today["measurements"] == 2  # water and steps, not the 5 events behind them


# ---------------------------------------------------------------- 2. goals

def test_a_measurement_goal_reads_each_days_value(person, make_user):
    other = make_user(time_zone="UTC").id
    measure(other, "waist", 70)
    measure(person, "waist", 90, on=YESTERDAY)
    measure(person, "waist", 89)
    measure(person, "waist", 88)  # the same day: replaces 89
    goal = services.set_goal(person, {"kind": "measurement", "measurement_kind": "waist", "target_value": 85,
                                      "target_date": "2027-03-31"}, "web")
    assert "error" not in goal, goal
    assert goal["goal"]["start_value"] == 88 and goal["progress"]["latest"] == 88
    (shown,) = [g for g in services.get_goals(person)["goals"] if g.get("measurement_kind") == "waist"]
    assert shown["latest"] == 88


# ---------------------------------------------------------------- 3. the timeline and the owner's counts

def test_the_timeline_gives_one_entry_a_kind_and_day(person, make_user):
    other = make_user(time_zone="UTC").id
    drink(other, 700)
    last = plan_day(person)
    measure(person, "steps", 4000, on=YESTERDAY)
    measure(person, "steps", 500, on=YESTERDAY, mode="increment")
    out = context_timeline.read_timeline(person, start=date.fromisoformat(YESTERDAY), end=date.fromisoformat(DAY),
                                         kinds=("measurement",))
    found = [(e["date"], e["data"]["measure"], e["data"]["value"]) for e in out["entries"]]
    assert sorted(found) == [(YESTERDAY, "steps", 4500), (DAY, "water_ml", 1000)]
    assert [e["id"] for e in out["entries"] if e["data"]["measure"] == "water_ml"] == [last]
    mine = context_timeline.read_timeline(other, start=date.fromisoformat(DAY), end=date.fromisoformat(DAY))
    assert [(e["data"]["measure"], e["data"]["value"]) for e in mine["entries"]] == [("water_ml", 700)]


def test_the_owner_counts_each_live_event(person, make_user):
    other = make_user(time_zone="UTC").id
    drink(other, 700)
    plan_day(person)
    gone = drink(person, 50)["id"]
    services.delete_entry(person, "measurement", gone, "web", revision=1)
    lines = {a["account_id"]: a["entries"] for a in services.owner_accounts()["accounts"]}
    assert lines[person] == 4 and lines[other] == 1  # raw live events, as weight counts raw readings


# ---------------------------------------------------------------- 4. the export

def test_the_export_carries_days_events_and_revisions(person, make_user):
    other = make_user(time_zone="UTC").id
    drink(other, 700)
    plan_day(person)
    waist = measure(person, "waist", 33.5, unit="in")["id"]
    services.edit_entry(person, "measurement", waist, {"value": 84, "revision": 1}, "web")
    gone = drink(person, 50)["id"]
    services.delete_entry(person, "measurement", gone, "web", revision=1)
    files = export.export_data(person)["files"]
    daily = table(files["measurements.csv"])
    assert daily[0] == DAILY_COLUMNS
    assert sorted((r[2], r[3]) for r in daily[1:]) == [("waist", "84"), ("water_ml", "1000")]
    found = table(files["measurement_events.csv"])
    assert found[0] == EVENT_COLUMNS
    shown = [dict(zip(found[0], r)) for r in found[1:]]
    assert len(shown) == 6 and all(int(r["id"]) > FLOOR for r in shown)  # 5 water events and the waist
    assert [r["mode"] for r in shown if r["kind"] == "water_ml"] == ["increment", "increment", "total", "increment",
                                                                     "increment"]
    assert [r["deleted_at"] != "" for r in shown] == [False] * 4 + [False, True]
    (w,) = [r for r in shown if r["kind"] == "waist"]
    assert (w["value"], w["original_value"], w["original_unit"], w["revision"]) == ("84", "84", "cm", "2")
    assert "700" not in files["measurement_events.csv"]
    prior = table(files["measurement_revisions.csv"])
    assert prior[0][:2] == ["entry_id", "revision"] and [r[0] for r in prior[1:]].count(str(waist)) == 1
    assert "33.5" in files["measurement_revisions.csv"]  # the value before the edit, as sent
    assert "measurement_events.csv" in files["README.txt"] and "measurement_revisions.csv" in files["README.txt"]


def test_the_streamed_export_writes_the_same_files(person, tmp_path):
    import zipfile
    plan_day(person)
    texts = export.export_data(person)["files"]
    sink = tmp_path / "out.zip"
    token = export.SINK.set(sink)
    try:
        out = export.export_data(person)
    finally:
        export.SINK.reset(token)
    assert out["rows"]["measurement_events.csv"] == 4 and out["rows"]["measurements.csv"] == 1
    with zipfile.ZipFile(sink) as archive:
        for name in ("measurements.csv", "measurement_events.csv", "measurement_revisions.csv", "README.txt"):
            assert archive.read(name).decode("utf-8") == texts[name]


@pytest.mark.old_side
def test_the_export_off_the_switch_has_no_event_files(make_user):
    uid = make_user(time_zone="UTC").id
    services.log_measurement(uid, {"kind": "water_ml", "value": 500}, "claude")
    files = export.export_data(uid)["files"]
    assert "measurement_events.csv" not in files and "measurement_revisions.csv" not in files
    assert files["README.txt"] == export.README
    assert table(files["measurements.csv"])[0] == DAILY_COLUMNS


# ---------------------------------------------------------------- 5. the import

def asked(*rows, dry=False):
    return {"rows": list(rows), "dry_run": dry, "length_unit": "in"}


def water(on, value):
    return {"kind": "measurement", "date": on, "measurement_kind": "water_ml", "value": value}


def waist(on, value):
    return {"kind": "measurement", "date": on, "measurement_kind": "waist", "value": value}


def test_an_import_previews_writes_repeats_and_finds_a_held_day(person, make_user):
    other = make_user(time_zone="UTC").id
    drink(other, 2000)  # another account's day is never this person's
    drink(person, 500)
    drink(person, 300)  # the day's value: 800
    sent = asked(waist(YESTERDAY, 33.5), water(YESTERDAY, 2000), water(DAY, 1200), water(DAY, 800), dry=True)
    preview = services.import_entries(person, sent, "claude")
    assert "error" not in preview, preview
    assert preview["counts"]["measurement"] == {"written": 2, "already_there": 1, "day_taken": 1, "failed": 0}
    assert preview["imported_last_24h"] == 0 and len(events(person)) == 2  # nothing written
    (taken,) = preview["day_taken"]
    with db.session_scope() as s:
        (held,) = measure_store.days(s, person, kinds=("water_ml",), start=date.fromisoformat(DAY))
        assert taken["entry_id"] == held.id and taken["row"] == 3
    done = services.import_entries(person, {**sent, "dry_run": False}, "claude")
    assert done["counts"]["measurement"] == preview["counts"]["measurement"]
    written = [e for e in events(person) if e[3] == IMPORTED]
    assert sorted(written) == [("waist", "total", 85.09, IMPORTED, "33.5", "in"),
                               ("water_ml", "total", 2000, IMPORTED, "2000", "ml")]
    with db.session_scope() as s:
        assert all(e.id > FLOOR and e.revision == 1 for e in s.scalars(select(measure_store.Event)))
        assert s.scalar(select(func.count()).select_from(Measurement)) == 0  # the old table takes nothing
    assert services.get_data(person, {"area": "measurements", "filters": {"kind": "water_ml"},
                                      "totals": {"value": ["sum"]}})["totals"]["values"] == [2800]
    again = services.import_entries(person, {**sent, "dry_run": False}, "claude")
    assert again["counts"]["measurement"]["written"] == 0 and again["counts"]["measurement"]["already_there"] == 3
    assert again["imported_last_24h"] == 2  # the quota counts the imported events
    assert len(events(other)) == 1


def test_a_deleted_imported_event_never_comes_back(person):
    sent = asked(water(YESTERDAY, 1500))
    services.import_entries(person, sent, "claude")
    with db.session_scope() as s:
        item = s.scalar(select(measure_store.Event.id).where(measure_store.Event.user_id == person))
    assert services.delete_entry(person, "measurement", item, "web", revision=1)["deleted"]
    again = services.import_entries(person, sent, "claude")
    assert again["counts"]["measurement"]["already_there"] == 1 and len(events(person)) == 1


def test_two_rows_of_one_day_in_one_call_hold_the_day(person):
    out = services.import_entries(person, asked(water(DAY, 1500), water(DAY, 1700)), "claude")
    assert out["counts"]["measurement"]["written"] == 1 and out["counts"]["measurement"]["day_taken"] == 1
    assert out["day_taken"][0]["by_row"] == 1


def test_an_edited_imported_event_is_still_found_by_its_key(person):
    sent = asked(waist(YESTERDAY, 33.5))
    services.import_entries(person, sent, "claude")
    with db.session_scope() as s:
        item = s.scalar(select(measure_store.Event.id).where(measure_store.Event.user_id == person))
    assert services.edit_entry(person, "measurement", item, {"value": 84, "revision": 1}, "web")["changed"]
    again = services.import_entries(person, sent, "claude")
    assert again["counts"]["measurement"]["already_there"] == 1 and again["counts"]["measurement"]["day_taken"] == 0


# ---------------------------------------------------------------- weight switched alone: the old table, as before

def test_weight_alone_keeps_every_reader_on_the_old_table(tmp_path, make_user):
    previous = config.get_settings()
    url = _migrated(tmp_path, "weight-only.db")
    engine = db.make_engine(url)
    weight_store.activate(engine, writer="candidate", historical_max=500)
    engine.dispose()
    try:
        config.use_settings(settings(database_url=url, rebuild_enabled=True, weight_writer="candidate"))
        assert weight_store.active() and not measure_store.active()
        uid = make_user(time_zone="UTC").id
        on = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()  # the clock is not fixed here
        services.log_measurement(uid, {"kind": "water_ml", "value": 500, "date": on}, "claude")
        services.log_measurement(uid, {"kind": "water_ml", "value": 600, "date": on}, "claude")  # replaces
        done = services.import_entries(uid, asked(waist(on, 33.5)), "claude")
        assert done["counts"]["measurement"]["written"] == 1
        answer = services.get_data(uid, {"area": "measurements"})
        assert sorted((r["kind"], r["value"]) for r in rows_of(answer)) == [("waist", 85.1), ("water_ml", 600)]  # get_data shows 1 dp
        files = export.export_data(uid)["files"]
        assert "measurement_events.csv" not in files and files["README.txt"] == export.README
        assert len(table(files["measurements.csv"])) == 4  # header, the replaced 500, the 600, the waist
        with db.session_scope() as s:
            assert s.scalar(select(func.count()).select_from(measure_store.events)) == 0
            assert s.scalar(select(func.count()).select_from(Measurement)) == 3
    finally:
        db.dispose()
        config.use_settings(previous)
