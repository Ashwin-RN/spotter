"""The switched measurement contract (Stage 3): body measurements, sleep, resting heart rate, water and steps on the
new store, on a fresh independently migrated database.

Water and steps are ordered events for a local day: a stated total replaces the running value at that point, an
increment adds to it. The other kinds keep one live value a day, replaced and restored as before. Every reader takes
the day's value from the one fold.
"""

from datetime import datetime, timedelta, timezone

from alembic import command
import pytest
from sqlalchemy import func, select

from app import config, db, exercises, services
from app.services import account, consent, export
from app import measure_store, weight_store
from tests.conftest import alembic_config, new_database, settings

NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
DAY = "2026-12-17"
YESTERDAY = "2026-12-16"
FLOOR = 700


def _migrated(tmp_path, name="measures.db"):
    url = "sqlite:///" + (tmp_path / name).as_posix()
    new_database(url)
    return url


@pytest.fixture
def switched(tmp_path, monkeypatch):
    previous = config.get_settings()
    url = _migrated(tmp_path)
    engine = db.make_engine(url)
    try:
        weight_store.activate(engine, writer="candidate", historical_max=500)
        measure_store.activate(engine, writer="candidate", historical_max=FLOOR)
    finally:
        engine.dispose()
    options = dict(database_url=url, rebuild_enabled=True, weight_writer="candidate", measure_writer="candidate")
    config.use_settings(settings(**options))
    clock = [NOW]
    monkeypatch.setattr(db, "utcnow", lambda: clock[0])
    with db.session_scope() as s:
        exercises.sync(s)
    try:
        yield options, clock
    finally:
        db.dispose()
        config.use_settings(previous)


@pytest.fixture
def person(switched, make_user):
    return make_user(time_zone="Asia/Kolkata").id


def measure(uid, kind, value, on=DAY, by="claude", **extra):
    return services.log_measurement(uid, dict(kind=kind, value=value, date=on, **extra), by)


def drink(uid, ml, **extra):
    return measure(uid, "water_ml", ml, mode="increment", **extra)


def live(uid, kind=None):
    events = measure_store.Event
    with db.session_scope() as s:
        query = select(events).where(events.user_id == uid, events.deleted_at.is_(None)).order_by(events.id)
        if kind:
            query = query.where(events.kind == kind)
        return [(e.kind, e.mode, e.value) for e in s.scalars(query)]


def day_value(uid, kind, on=DAY):
    """The day's value as get_log gives it."""
    log = services.get_log(uid, date=on)
    found = [m for d in log["days"] for m in d.get("measurements", []) if m["kind"] == kind]
    assert len(found) <= 1, found  # one line a kind a day, however many events
    return found[0]["value"] if found else None


# ---------------------------------------------------------------- the plan's own cases

def test_water_adds_and_a_stated_total_reconciles(person):
    first = drink(person, 500)
    assert first["id"] > FLOOR and first["measurement"]["mode"] == "increment" and first["day"]["value"] == 500
    assert drink(person, 250)["day"]["value"] == 750
    total = measure(person, "water_ml", 900, mode="total")
    assert total["day"]["value"] == 900 and total["replaced"] is None
    last = drink(person, 100)
    assert last["day"] == {"date": DAY, "value": 1000, "events": 4}
    assert live(person) == [("water_ml", "increment", 500), ("water_ml", "increment", 250),
                            ("water_ml", "total", 900), ("water_ml", "increment", 100)]  # every drink is kept
    assert day_value(person, "water_ml") == 1000
    assert "1,000" in last["summary"]


def test_steps_default_to_the_latest_total_and_take_an_increment(person):
    assert measure(person, "steps", 4000)["measurement"]["mode"] == "total"  # unmarked steps: a total
    assert measure(person, "steps", 9000)["day"]["value"] == 9000
    assert measure(person, "steps", 500, mode="increment")["day"]["value"] == 9500
    assert day_value(person, "steps") == 9500
    assert len(live(person, "steps")) == 3


def test_unmarked_water_stays_a_total(person):
    drink(person, 500)
    drink(person, 250)
    out = measure(person, "water_ml", 600)  # a client with the old schema: no mode
    assert out["measurement"]["mode"] == "total" and out["day"]["value"] == 600 and out["replaced"] is None
    assert len(live(person, "water_ml")) == 3  # nothing was thrown away to make room


def test_edit_delete_undo_and_restore_recompute_in_the_original_order(person):
    drink(person, 500)
    drink(person, 250)
    total = measure(person, "water_ml", 900, mode="total")["id"]
    drink(person, 100)
    edit = services.edit_entry(person, "measurement", total, {"value": 800, "revision": 1}, "web")
    assert edit["changed"] == ["value"] and edit["after"]["revision"] == 2
    assert day_value(person, "water_ml") == 900
    stale = services.edit_entry(person, "measurement", total, {"value": 700, "revision": 1}, "web")
    assert stale["error"] == "stale_revision" and day_value(person, "water_ml") == 900
    assert services.restore_entry(person, "measurement", total, "web", undo_edit=True, revision=2)["undone"]
    assert day_value(person, "water_ml") == 1000
    assert services.delete_entry(person, "measurement", total, "web", revision=3)["deleted"]
    assert day_value(person, "water_ml") == 850  # 500 + 250 + 100: the total no longer stands in the way
    assert services.restore_entry(person, "measurement", total, "web", revision=4)["restored"]
    assert day_value(person, "water_ml") == 1000  # back in its own place, not at the end


def test_an_earlier_drink_edited_before_a_total_changes_nothing_after_it(person):
    early = drink(person, 500)["id"]
    measure(person, "water_ml", 900, mode="total")
    drink(person, 100)
    services.edit_entry(person, "measurement", early, {"value": 700, "revision": 1}, "web")
    assert day_value(person, "water_ml") == 1000


def test_a_backdated_event_lands_on_its_own_day_and_in_its_own_place(person):
    drink(person, 300, on=YESTERDAY)
    drink(person, 400)
    assert day_value(person, "water_ml", YESTERDAY) == 300 and day_value(person, "water_ml") == 400
    # a time given: 10:00 total, then an 08:00 drink reported late sits before it
    measure(person, "water_ml", 900, on=YESTERDAY, mode="total", occurred_at="2026-12-16T10:00:00+05:30")
    late = drink(person, 250, on=YESTERDAY, occurred_at="2026-12-16T08:00:00+05:30")
    # 08:00 +250, 10:00 total 900, then the first drink of 300, which has no time and so follows the timed ones
    assert late["day"]["value"] == 1200
    assert drink(person, 50, on=YESTERDAY)["day"]["value"] == 1250  # no time: after them, in capture order
    wrong = drink(person, 60, on=YESTERDAY, occurred_at="2026-12-17T08:00:00+05:30")
    assert wrong["error"] == "invalid_date"


def test_an_identical_drink_inside_ten_minutes_is_asked_about(person):
    first = drink(person, 250)
    again = drink(person, 250)
    assert again["duplicate"] and again["id"] == first["id"] and len(live(person)) == 1
    assert not drink(person, 250, allow_repeat=True)["duplicate"]
    assert day_value(person, "water_ml") == 500
    same_number_as_a_total = measure(person, "water_ml", 250, mode="total")
    assert not same_number_as_a_total["duplicate"]  # a total of 250 is not the drink of 250


def test_refusals_write_nothing(person):
    assert measure(person, "waist", 84, mode="increment")["error"] == "invalid_field"  # only water and steps add
    assert measure(person, "water_ml", 500, mode="sip")["error"] == "invalid_field"
    assert measure(person, "water_ml", 0, mode="increment")["error"] == "invalid_field"
    assert measure(person, "steps", 12.5)["error"] == "invalid_field"
    measure(person, "water_ml", 19_900, mode="total")
    over = drink(person, 200)
    assert over["error"] == "invalid_field" and day_value(person, "water_ml") == 19_900  # past the day's range
    assert live(person) == [("water_ml", "total", 19_900)]


def test_a_delete_cannot_take_the_day_past_its_range(person):
    measure(person, "water_ml", 15_000, mode="total")
    held = measure(person, "water_ml", 500, mode="total")["id"]
    drink(person, 15_000)
    assert day_value(person, "water_ml") == 15_500
    gone = services.delete_entry(person, "measurement", held, "web")
    assert gone["error"] == "invalid_field" and day_value(person, "water_ml") == 15_500


def test_the_sweep_finishes_with_weight_alone_at_0023(tmp_path, make_user, monkeypatch):
    from app import calllog
    previous = config.get_settings()
    url = "sqlite:///" + (tmp_path / "at-0023.db").as_posix()
    new_database(url, "0023")  # the measurement tables are not there yet
    engine = db.make_engine(url)
    weight_store.activate(engine, writer="candidate", historical_max=500)
    engine.dispose()
    try:
        config.use_settings(settings(database_url=url, rebuild_enabled=True, weight_writer="candidate"))
        make_user(time_zone="UTC")
        monkeypatch.setattr(calllog, "_swept_keys", None)
        monkeypatch.setattr(calllog, "_retry_keys", None)
        calllog.sweep()
        assert calllog._swept_keys is not None and calllog._retry_keys is None  # marked done: nothing failed
    finally:
        db.dispose()
        config.use_settings(previous)


# ---------------------------------------------------------------- the kinds that keep one value a day

@pytest.mark.parametrize("kind, first, second", [("waist", 84, 83.5), ("sleep_hours", 7.5, 8),
                                                 ("resting_hr", 58, 56), ("thigh", 55, 56)])
def test_the_other_kinds_replace_and_restore(person, kind, first, second):
    old = measure(person, kind, first)
    new = measure(person, kind, second)
    assert new["replaced"]["id"] == old["id"] and new["day"] == {"date": DAY, "value": second, "events": 1}
    assert live(person) == [(kind, "total", second)] and day_value(person, kind) == second
    back = services.restore_entry(person, "measurement", old["id"], "claude")
    assert back["restored"] and [r["id"] for r in back["replaced"]] == [new["id"]]  # swapped, as before
    assert live(person) == [(kind, "total", first)]


def test_a_measurement_in_inches_keeps_what_was_sent(person):
    out = measure(person, "waist", 33.5, unit="in")
    row = out["measurement"]
    assert (row["value"], row["unit"], row["original_value"], row["original_unit"]) == (85.09, "cm", "33.5", "in")
    services.update_settings(person, {"weight_unit": "lb", "distance_unit": "mi"}, "web")
    services.update_settings(person, {"weight_unit": "kg", "distance_unit": "km"}, "web")
    assert day_value(person, "waist") == 85.09
    events = export.export_data(person)["files"]["measurement_events.csv"]
    assert "33.5" in events and ",in" in events
    assert measure(person, "steps", 4000, unit="in")["error"] == "invalid_field"  # a length unit on a count


# ---------------------------------------------------------------- one value on every surface

def test_readers_and_the_export_agree(person):
    drink(person, 500)
    drink(person, 250)
    measure(person, "water_ml", 900, mode="total")
    drink(person, 100)
    measure(person, "steps", 4000, on=YESTERDAY)
    measure(person, "steps", 500, on=YESTERDAY, mode="increment")
    summed = services.get_data(person, {"area": "measurements", "filters": {"kind": "water_ml"},
                                        "totals": {"value": ["sum"]}})
    assert "error" not in summed and summed["totals"]["values"] == [1000]  # the day's value, not 1,750
    answer = services.get_data(person, {"area": "measurements"})
    rows = [dict(zip(answer["columns"], row)) for row in answer["rows"]]
    assert sorted((r["date"], r["kind"], r["value"]) for r in rows) == [(YESTERDAY, "steps", 4500),
                                                                        (DAY, "water_ml", 1000)]
    files = export.export_data(person)["files"]
    daily = files["measurements.csv"].strip().splitlines()
    assert len(daily) == 3 and any("water_ml" in line and "1000" in line for line in daily)  # header and 2 days
    assert len(files["measurement_events.csv"].strip().splitlines()) == 7  # header and every event
    assert "increment" in files["measurement_events.csv"]
    assert "measurement_revisions.csv" in files


def test_the_day_shows_each_event_for_water_and_steps(person):
    drink(person, 500)
    measure(person, "water_ml", 900, mode="total")
    log = services.get_log(person, date=DAY)
    (line,) = [m for m in log["days"][0]["measurements"] if m["kind"] == "water_ml"]
    assert line["value"] == 900 and [(e["mode"], e["value"]) for e in line["events"]] == [("increment", 500),
                                                                                         ("total", 900)]
    assert all(e["id"] > FLOOR and e["revision"] == 1 for e in line["events"])


def test_a_measurement_goal_reads_the_new_store(person):
    measure(person, "waist", 90, on=YESTERDAY)
    measure(person, "waist", 89)
    goal = services.set_goal(person, {"kind": "measurement", "measurement_kind": "waist", "target_value": 85,
                                      "target_date": "2027-03-31"}, "web")
    assert "error" not in goal
    assert goal["goal"]["start_value"] == 89  # where the person is now: the latest day's value
    assert goal["progress"]["latest"] == 89


# ---------------------------------------------------------------- the shared transaction, permissions, erasure

def test_a_keyed_retry_writes_once_and_replays(person):
    from app.services.weight import atomic
    sent = {"kind": "water_ml", "value": 250, "mode": "increment"}
    work = lambda: drink(person, 250, allow_repeat=True)  # noqa: E731
    first = atomic(person, "log", "drink-key-01", sent, work)
    assert atomic(person, "log", "drink-key-01", sent, work) == first and len(live(person)) == 1
    assert atomic(person, "log", "drink-key-01", {**sent, "value": 300}, work)["error"] == "key_reused"


def test_withdrawn_consent_refuses_and_purge_erases(person, make_user):
    other = make_user(time_zone="UTC").id
    drink(other, 300)
    item = drink(person, 500)["id"]
    services.edit_entry(person, "measurement", item, {"value": 600, "revision": 1}, "web")
    consent.take_back(person, "assistant")
    assert "error" in drink(person, 100)
    consent.agree(person, consent.BOXES)
    assert account.purge(person)["purged"]
    with db.session_scope() as s:
        for table in (measure_store.events, measure_store.history):
            assert s.scalar(select(func.count()).select_from(table).where(table.c.user_id == person)) == 0
    assert day_value(other, "water_ml") == 300
    assert measure_store.Event in account.ERASED and measure_store.PriorEvent in account.ERASED


def test_another_account_cannot_reach_an_event(person, make_user):
    other = make_user(time_zone="UTC").id
    item = drink(person, 500)["id"]
    assert services.edit_entry(other, "measurement", item, {"value": 1}, "web")["error"] == "not_found"
    assert services.delete_entry(other, "measurement", item, "web")["error"] == "not_found"
    assert services.restore_entry(other, "measurement", item, "web")["error"] == "not_found"
    assert day_value(other, "water_ml") is None and day_value(person, "water_ml") == 500


# ---------------------------------------------------------------- the switch itself

def test_weight_alone_leaves_measurements_on_the_old_table(tmp_path, make_user):
    previous = config.get_settings()
    url = _migrated(tmp_path, "weight-only.db")
    engine = db.make_engine(url)
    weight_store.activate(engine, writer="candidate", historical_max=500)
    engine.dispose()
    try:
        config.use_settings(settings(database_url=url, rebuild_enabled=True, weight_writer="candidate"))
        assert not measure_store.active()
        uid = make_user(time_zone="UTC").id
        out = services.log_measurement(uid, {"kind": "water_ml", "value": 500}, "claude")
        assert "id" in out and "day" not in out and "mode" not in out["measurement"]
        with db.session_scope() as s:
            assert s.scalar(select(func.count()).select_from(measure_store.events)) == 0
    finally:
        db.dispose()
        config.use_settings(previous)


def test_activation_needs_weight_first_a_proven_floor_and_happens_once(tmp_path):
    url = _migrated(tmp_path, "order.db")
    engine = db.make_engine(url)
    try:
        with pytest.raises(weight_store.WrongWriter):
            measure_store.activate(engine, writer="candidate", historical_max=FLOOR)  # weight has not switched
        weight_store.activate(engine, writer="candidate", historical_max=500)
        with engine.begin() as c:
            c.exec_driver_sql("""INSERT INTO user (provider,subject,time_zone,created_at,updated_at,last_seen_at)
                VALUES ('workos','before','UTC',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
            c.exec_driver_sql("""INSERT INTO measurement(id,user_id,date,kind,value,unit,logged_by,dedupe_key,
                created_at,updated_at) VALUES (40,1,'2026-12-12','waist',84,'cm','web','old',CURRENT_TIMESTAMP,
                CURRENT_TIMESTAMP)""")
        with pytest.raises(weight_store.WrongWriter):
            measure_store.activate(engine, writer="other", historical_max=FLOOR)  # one writer for the process
        with pytest.raises(weight_store.WrongWriter):
            measure_store.activate(engine, writer="candidate", historical_max=39)  # misses an allocated id
        measure_store.activate(engine, writer="candidate", historical_max=FLOOR)
        with pytest.raises(weight_store.WrongWriter):
            measure_store.activate(engine, writer="candidate", historical_max=FLOOR)
        with pytest.raises(Exception, match="retired"):
            with engine.begin() as c:  # the old table takes no more writes
                c.exec_driver_sql("UPDATE measurement SET value = 85 WHERE id = 40")
    finally:
        engine.dispose()


def test_a_process_without_the_row_is_refused(tmp_path):
    previous = config.get_settings()
    url = _migrated(tmp_path, "stale.db")
    engine = db.make_engine(url)
    weight_store.activate(engine, writer="candidate", historical_max=500)
    engine.dispose()
    try:
        config.use_settings(settings(database_url=url, rebuild_enabled=True, weight_writer="candidate",
                                     measure_writer="candidate"))
        with pytest.raises(weight_store.WrongWriter):
            with db.session_scope() as s:
                s.execute(select(func.count()).select_from(measure_store.events))
    finally:
        db.dispose()
        config.use_settings(previous)


def test_old_measurements_stay_out_of_reads_and_in_the_legacy_export(tmp_path):
    previous = config.get_settings()
    url = "sqlite:///" + (tmp_path / "populated.db").as_posix()
    cfg = alembic_config(url)
    command.upgrade(cfg, "0023")
    engine = db.make_engine(url)
    with engine.begin() as c:
        c.exec_driver_sql("""INSERT INTO user (provider,subject,time_zone,created_at,updated_at,last_seen_at)
            VALUES ('workos','before','UTC',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
        c.exec_driver_sql("""INSERT INTO measurement(user_id,date,kind,value,unit,logged_by,dedupe_key,created_at,
            updated_at) VALUES (1,'2026-12-12','waist',84,'cm','web','old',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
    command.upgrade(cfg, "head")
    weight_store.activate(engine, writer="first", historical_max=900)
    measure_store.activate(engine, writer="first", historical_max=900)
    engine.dispose()
    try:
        config.use_settings(settings(database_url=url, rebuild_enabled=True, weight_writer="first",
                                     measure_writer="first"))
        consent.agree(1, consent.BOXES)
        log = services.get_log(1, date="2026-12-12", any_date=True)
        assert not any(d.get("measurements") for d in log["days"])
        assert services.edit_entry(1, "measurement", 1, {"value": 80}, "web")["error"] == "not_found"  # an old id
        assert "84" not in export.export_data(1)["files"]["measurements.csv"]
        assert "84" in export.export_data(1, legacy=True)["files"]["measurements.csv"]
    finally:
        db.dispose()
        config.use_settings(previous)


def test_no_edit_undo_or_restore_takes_a_day_past_its_range(person):
    """A day's total stays in its range whichever day the change is felt on: the one it comes to and the one it leaves."""
    after = datetime.fromisoformat(DAY).date() - timedelta(days=1)
    first = drink(person, 15_000)["id"]
    total = measure(person, "water_ml", 1_000, mode="total")["id"]  # holds the first back
    drink(person, 6_000)
    left = services.edit_entry(person, "measurement", total, {"date": after.isoformat()}, "claude")
    assert left["error"] == "invalid_field" and "21,000" in left["message"]  # 15,000 + 6,000 is what it would leave
    assert services.edit_entry(person, "measurement", total, {"value": 15_000}, "claude")["error"] == "invalid_field"
    assert day_value(person, "water_ml") == 7_000 and live(person, "water_ml")
    small = services.edit_entry(person, "measurement", first, {"value": 200}, "claude")
    assert small["summary"] == "Measurement changed: value from 15,000 ml to 200 ml."
    assert services.edit_entry(person, "measurement", total, {"date": after.isoformat()}, "claude")["changed"] == ["date"]
    back = services.restore_entry(person, "measurement", first, "claude", undo_edit=True)
    assert back["error"] == "invalid_field" and day_value(person, "water_ml") == 6_200  # 200 + 6,000 still


def test_an_edit_in_inches_keeps_what_was_sent_and_its_undo_brings_the_first_back(person):
    made = measure(person, "waist", 33, unit="in")["id"]
    out = services.edit_entry(person, "measurement", made, {"value": 32, "unit": "in"}, "claude")
    assert out["summary"] == "Measurement changed: value from 83.8 cm to 81.3 cm."
    assert (out["after"]["original_value"], out["after"]["original_unit"]) == ("32", "in")
    back = services.restore_entry(person, "measurement", made, "claude", undo_edit=True)["entry"]
    assert (back["value"], back["original_value"], back["original_unit"]) == (83.82, "33", "in")
    assert measure(person, "waist", 33, unit="in")["duplicate"] is True  # found again by what it holds now
