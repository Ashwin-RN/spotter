"""What was said of a set, a workout and a cardio entry, brought in by a file or a chat, and given to entries already there
(docs/contracts/figures-phase-2.md, 2g): taken as log takes it, filled only where nobody has said it, counted by itself,
undone with the import, and back whole from Spotter's own export. The page's script runs in node on made-up files. Fixed
seeds, no network."""
import io
import json
import random
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import db, details, fitness_store, import_store, services, shapes
from app.services import export, import_file, import_history, import_parts, import_undo, imports
from tests import round_trip
from tests.live import brought_in
from tests.test_day_people import PEOPLE, ago, nothing, one_entry, ten_years
from tests.test_import_parts_page import PAGE, batch_of, post, text_of
from tests.test_import_script import NODE
from tests.test_import_script_details import Script, hevy
from tests.test_pieces_areas import Diary
from tests.test_rebirth_import_page import group, shown, staged, yes
from tests.test_rebirth_memory import ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

Session, Cardio, Item = fitness_store.ActivitySession, fitness_store.ActivityCardio, import_store.Item
SQUAT, BENCH, RUN = "Back Squat", "Bench Press", "Outdoor Run"
DAY = "2026-12-12"
START = "2026-12-12T18:30:00+00:00"
needs_node = pytest.mark.skipif(NODE is None, reason="node is not on this machine: the page's script cannot be run")


def one(kg=100, reps=5, lift=SQUAT, **said) -> dict:
    return {"exercise": lift, "weight": kg, "reps": reps, **said}


def workout(*sets, on=DAY, **said) -> dict:
    return {"kind": "lift_session", "date": on, "sets": list(sets) or [one()], **said}


def ride(on=DAY, minutes=30, distance=5, **said) -> dict:
    return {"kind": "cardio_entry", "date": on, "exercise": RUN, "minutes": minutes, "distance": distance, **said}


def entries(uid, model=Session, live=True) -> list[dict]:
    """Every entry as the store has it, a workout with its sets: what a change of any part of one shows in."""
    out = []
    with db.new_session() as s:
        for row in s.scalars(select(model).where(model.user_id == uid).order_by(model.date, model.id)):
            if live and row.deleted_at is not None:
                continue
            held = {c.name: getattr(row, c.name) for c in row.__table__.columns}
            if model is Session:
                held["sets"] = [{c.name: getattr(x, c.name) for c in x.__table__.columns}
                                for x in sorted(row.sets, key=lambda x: x.id)]
            out.append(held)
    return out


def said_of(entry: dict) -> dict:
    return details.load(entry["details"])


def said_in(entry: dict) -> list[dict]:
    return [details.load(x["details"]) for x in entry["sets"]]


def numbers(entry: dict) -> dict:
    """An entry without what a fill may give it: its details, its start, and that it moved on."""
    out = {k: v for k, v in entry.items() if k not in ("details", "occurred_at", "original_time", "revision", "updated_at")}
    if "sets" in out:
        out["sets"] = [{k: v for k, v in x.items() if k != "details"} for x in out["sets"]]
    return out


def as_it_was(entry: dict) -> dict:
    """An entry without its count of changes and the ids of its sets, which an undo of any change makes anew."""
    out = {k: v for k, v in entry.items() if k not in ("revision", "updated_at")}
    if "sets" in out:
        out["sets"] = [{k: v for k, v in x.items() if k != "id"} for x in out["sets"]]
    return out


def imported(uid, *rows, **extra) -> int:
    batch = staged(uid, *rows, **extra)
    import_parts.run_until_idle()
    done = ok(yes(uid, batch))
    assert not done.get("changed"), done
    import_parts.run_until_idle()
    return batch


def undone(uid, batch) -> dict:
    view = import_history.undo_view(uid, batch)
    out = ok(import_history.undo(uid, batch, view["code"]))
    import_parts.run_until_idle()
    return out


# ---------------------------------------------------------------- a row says it as log does

EACH = [("reps_left", 0), ("reps_left", 10), ("rpe", 7), ("rpe", 10), ("rir", 1.5), ("warm_up", True), ("warm_up", False),
        ("side", "left"), ("side", "both"), ("rest_s", 0), ("rest_s", 3600), ("technique", ["paused", "Paused", "no touch"]),
        ("setup", ["seat 4"])]
EACH_WHOLE = [("lift_session", "effort", 0), ("lift_session", "effort", 10), ("lift_session", "minutes", 1),
              ("lift_session", "minutes", 600), ("lift_session", "gear", ["belt"]), ("cardio_entry", "effort", 7.5),
              ("cardio_entry", "moving_min", 30), ("cardio_entry", "climbed_m", 20000), ("cardio_entry", "climbed_ft", 1000),
              ("cardio_entry", "gear", ["blue Pegasus"]), ("cardio_entry", "route", ["river loop"]),
              ("cardio_entry", "match", ["Sam", "doubles"]), ("cardio_entry", "result", ["won"])]


@pytest.mark.parametrize("name, value", EACH)
@pytest.mark.parametrize("chat", [True, False], ids=["chat", "page"])
def test_a_set_keeps_what_log_keeps_of_the_same_words(person, name, value, chat):
    ok(services.log_lifts(person, {"date": "2026-12-10", "sets": [
        {"exercise": SQUAT, "weight_kg": 100, "reps": 5, "details": {name: value}}]}, "claude"))
    row = workout(one(**{name: value}, times=2), one(90))
    done = brought_in(person, {"rows": [row], "weight_unit": "kg"}) if chat else imported(person, row)
    logged, brought = entries(person)
    assert said_in(brought) == [said_in(logged)[0], said_in(logged)[0], {}], done


@pytest.mark.parametrize("kind, name, value", EACH_WHOLE)
def test_a_whole_keeps_what_log_keeps_of_the_same_words(person, kind, name, value):
    lift = kind == "lift_session"
    log, said = (services.log_lifts, {"sets": [{"exercise": SQUAT, "weight_kg": 100, "reps": 5}]}) if lift else (
        services.log_cardio, {"exercise": RUN, "minutes": 30, "distance_km": 5})
    ok(log(person, {"date": "2026-12-10", **said, "details": {name: value}, "occurred_at": "2026-12-10T18:30:00+00:00"}, "claude"))
    imported(person, (workout if lift else ride)(**{name: value}, start=START))
    logged, brought = entries(person, Session if lift else Cardio)
    assert said_of(brought) == said_of(logged) != {}
    assert (brought["occurred_at"], brought["original_time"]) == (datetime(2026, 12, 12, 18, 30, tzinfo=timezone.utc), START)
    assert brought["revision"] == 1


@pytest.mark.parametrize("name, value", [("reps_left", 10.5), ("reps_left", -1), ("reps_left", 1.2), ("rpe", 6.5), ("rpe", 11),
                                         ("warm_up", "maybe"), ("side", "up"), ("rest_s", 3601), ("technique", list("abcdef")),
                                         ("setup", ["x" * 65])])
def test_a_set_is_refused_in_logs_words_and_the_others_go_in(person, name, value):
    _, err = details.check("set", {name: value})
    out = ok(services.import_entries(person, {"rows": [workout(one(), one(90, **{name: value}))], "weight_unit": "kg"}, "claude"))
    [fault] = out["failed"]
    assert fault["message"].startswith(f"Row 1, set 2: {err['message']}") and fault["fix"] == err["fix"]
    assert out["counts"]["lift_session"]["written"] == 1


@pytest.mark.parametrize("row, name", [(workout(effort=11), "effort"), (workout(minutes=0), "minutes"),
                                       (ride(moving_min=31), "moving_min"), (ride(climbed_m=20001), "climbed_m"),
                                       (ride(result=["abandoned"]), "result")])
def test_a_whole_is_refused_in_logs_words(person, row, name):
    _, err = details.check(row["kind"], {name: row[name]}, row)
    out = ok(services.import_entries(person, {"rows": [row], "weight_unit": "kg", "distance_unit": "km"}, "claude"))
    [fault] = out["failed"]
    assert fault["message"] == f"Row 1: {err['message']}" and fault["fix"] == err["fix"]


def test_a_field_that_is_no_detail_of_its_level_is_named_with_those_that_are(person):
    rows = [workout(one(effort=5)), workout(reps_left=1, on="2026-12-11"), ride(minutes=30, technique=["paused"])]
    out = ok(services.import_entries(person, {"rows": rows, "weight_unit": "kg", "distance_unit": "km"}, "claude"))
    a, b, c = out["failed"]
    assert "'effort' is not a field of a set" in a["message"] and "reps_left" in a["fix"] and "technique" in a["fix"]
    assert "'reps_left' is not a field" in b["message"] and "effort" in b["fix"] and "start" in b["fix"]
    assert "'technique' is not a field" in c["message"] and "moving_min" in c["fix"]


@pytest.mark.parametrize("start, zone, taken", [
    (START, "UTC", True), ("2026-12-12T23:30:00-05:00", "UTC", True), ("2026-12-12T23:30:00Z", "Asia/Tokyo", True),
    ("2026-12-13T01:00:00+00:00", "America/New_York", True), ("2026-12-13T01:00:00+00:00", "UTC", False),
    ("2026-12-12T18:30:00", "UTC", False), ("2026-12-12", "UTC", False), ("early", "UTC", False), (1830, "UTC", False)])
def test_a_start_is_on_its_rows_day_by_the_persons_zone_or_by_its_own_clock(person, start, zone, taken):
    ok(services.update_settings(person, {"time_zone": zone}, "web"))
    out = ok(services.import_entries(person, {"rows": [workout(start=start)], "weight_unit": "kg"}, "claude"))
    assert [f["message"] for f in out["failed"]] == ([] if taken else ["Row 1: The time does not match this local day."])


def test_what_is_said_is_in_no_key_and_no_content(person):
    plain, told = workout(one(times=2)), workout(one(times=2, reps_left=2), effort=7, start=START)
    with db.session_scope() as s:
        from app.models import User
        user, out = s.get(User, person), []
        for row in (plain, told, ride(), ride(effort=3, start=START)):
            bound = {"namespace": None}
            imports._run(s, user, [row], True, {"weight_unit": "kg", "distance_unit": "km"}, bound=bound)
            out += bound["decided"]
    a, b, c, d = out
    assert (a["key"], a["content"], a["match"]) == (b["key"], b["content"], b["match"])
    assert (c["key"], c["content"], c["match"]) == (d["key"], d["content"], d["match"])
    values = imports.unit_values(a)  # and with nothing said a frozen row is what it was
    assert set(values) == {"notes", "dedupe_key", "sets"} and {len(x) for x in values["sets"]} == {6}


# ---------------------------------------------------------------- one Hevy file, sent before and after

@pytest.fixture
def page(site, tmp_path):
    script = Script(site[0], site[2], tmp_path)
    script.zone = "UTC"
    return script


def send(page, data, *chosen, **more) -> tuple[int, dict]:
    """The file read by the page's script, sent and previewed."""
    batch = batch_of(post(page.client, action="stage", rows=json.dumps(page.sent(data, *chosen, **more))))
    import_parts.run_until_idle()
    return batch, import_file.view(page.uid, batch)


def say_yes(page, batch, view):
    r = post(page.client, action="confirm", batch=str(batch), version=view["version"])
    assert r.status_code == 303, r.text[-500:]
    import_parts.run_until_idle()


SENT_BEFORE = workout(one("100", "5", times=2), notes="rpe, Back Squat: set 1 8, set 2 9")  # as the page sent it before
FILE = hevy(("normal", "8"), ("normal", "9"))
FILLED = [{"reps_left": 2}, {"reps_left": 1}]


@needs_node
def test_a_hevy_file_sent_before_and_again_after_and_a_third_time(page):
    imported(page.uid, SENT_BEFORE, source="hevy")
    [before] = entries(page.uid)
    batch, view = send(page, FILE)
    assert view["fills"] == 1 and view["writes"] == 0 and group(view, "duplicate")["rows"] == 2
    said = "1 workout already there gets its start time, reps left and length. Nothing else of it changes."
    assert view["summary"].endswith(said) and "Would write no new entry." in view["summary"]
    shown_page = page.client.get(f"{PAGE}?batch={batch}").text
    assert said in text_of(shown_page) and "Yes, fill in 1 entry" in shown_page
    assert entries(page.uid) == [before]  # nothing before the yes
    say_yes(page, batch, view)
    [after] = entries(page.uid)
    assert said_in(after) == FILLED and said_of(after) == {"minutes": 70}
    assert (after["original_time"], after["revision"]) == (START, 2)
    assert numbers(after) == numbers(before) and after["notes"] == SENT_BEFORE["notes"]
    with db.new_session() as s:
        [kept] = s.scalars(select(fitness_store.Revision).where(fitness_store.Revision.user_id == page.uid))
        assert (kept.why, kept.entry_id) == ("edit", after["id"]) and "details" not in json.loads(kept.before)
    text = text_of(page.client.get(f"{PAGE}?batch={batch}").text)
    assert "It filled in what nobody had said on 1 of your entries that was already there." in text
    assert "took the place of" not in text
    batch, view = send(page, FILE)
    assert "fills" not in view and "Would write nothing." in view["summary"] and "already there get" not in view["summary"]
    say_yes(page, batch, view)
    assert entries(page.uid) == [after]


@needs_node
def test_sent_again_after_an_edit_by_hand_each_detail_goes_to_its_set(page):
    imported(page.uid, SENT_BEFORE, source="hevy")
    [row] = entries(page.uid)
    ok(services.edit_entry(page.uid, "lift_session", row["id"], {"sets": [
        {"exercise": SQUAT, "weight_kg": 60, "reps": 10}, {"exercise": SQUAT, "weight_kg": 100, "reps": 5},
        {"exercise": SQUAT, "weight_kg": 102.5, "reps": 5}]}, "web"))
    [mine] = entries(page.uid)
    batch, view = send(page, FILE)
    assert (view["writes"], view["fills"], view["clash_days"]) == (0, 1, 0)
    say_yes(page, batch, view)
    [after] = entries(page.uid)
    assert numbers(after) == numbers(mine) and said_in(after) == [{}, *FILLED]
    undone(page.uid, batch)
    assert [as_it_was(x) for x in entries(page.uid)] == [as_it_was(mine)]


@needs_node
def test_a_workout_moved_to_another_day_is_not_written_again_and_takes_no_start_of_the_old_day(page):
    imported(page.uid, SENT_BEFORE, source="hevy")
    [row] = entries(page.uid)
    ok(services.edit_entry(page.uid, "lift_session", row["id"], {"date": "2026-12-14"}, "web"))
    batch, view = send(page, FILE)
    assert view["writes"] == 0
    say_yes(page, batch, view)
    [after] = entries(page.uid)
    assert (after["date"].isoformat(), after["occurred_at"], after["original_time"]) == ("2026-12-14", None, None)
    assert said_in(after) == FILLED and said_of(after) == {"minutes": 70}


@needs_node
@pytest.mark.parametrize("edited", [False, True])
def test_a_workout_deleted_since_stays_deleted_and_is_given_nothing(page, edited):
    imported(page.uid, SENT_BEFORE, source="hevy")
    [row] = entries(page.uid)
    if edited:
        ok(services.edit_entry(page.uid, "lift_session", row["id"], {"sets": [
            {"exercise": SQUAT, "weight_kg": 90, "reps": 5}]}, "web"))
    ok(services.delete_entry(page.uid, "lift_session", row["id"], "web"))
    held = entries(page.uid, live=False)
    batch, view = send(page, FILE)
    assert view["writes"] == 0 and "fills" not in view and group(view, "duplicate")["rows"] == 2
    say_yes(page, batch, view)
    assert entries(page.uid, live=False) == held


@needs_node
def test_the_undo_takes_back_what_was_filled_and_no_more_and_the_file_fills_again(page):
    first = imported(page.uid, SENT_BEFORE, source="hevy")
    ok(services.log_cardio(page.uid, {"exercise": RUN, "minutes": 20, "date": DAY}, "web"))
    [before], [run] = entries(page.uid), entries(page.uid, Cardio)
    batch, view = send(page, FILE)
    say_yes(page, batch, view)
    text = text_of(page.client.get(f"{PAGE}?batch={batch}&undo=1").text)
    assert "Goes back as it was" in text and "what it added is taken out" in text
    assert "filled in" in import_history.listing(page.uid)[0]["kinds"]
    view = import_history.undo_view(page.uid, batch)
    assert (view["goes"]["count"], view["back"]["count"]) == (0, 1)
    undone(page.uid, batch)
    [after] = entries(page.uid)
    assert as_it_was(after) == as_it_was(before) and entries(page.uid, Cardio) == [run]
    assert "It had filled in 1 of your entries." in text_of(page.client.get(f"{PAGE}?batch={batch}").text)
    batch, view = send(page, FILE)
    assert view["fills"] == 1
    say_yes(page, batch, view)
    assert said_in(entries(page.uid)[0]) == FILLED
    assert first != batch


# ---------------------------------------------------------------- the one rule of filling

WHOLE = workout(one(reps_left=2, side="left", technique=["paused"]), one(90, reps_left=3), effort=7, minutes=50, gear=["belt"],
                start=START)


def test_a_fill_changes_nothing_that_was_said_and_brings_the_rest(person):
    ok(services.log_lifts(person, {"date": DAY, "details": {"effort": 9}, "sets": [
        {"exercise": SQUAT, "weight_kg": 100, "reps": 5, "details": {"reps_left": 0, "warm_up": False}},
        {"exercise": SQUAT, "weight_kg": 90, "reps": 5}]}, "claude"))
    [mine] = entries(person)
    imported(person, WHOLE)
    [after] = entries(person)
    assert said_of(after) == {"effort": 9, "minutes": 50, "gear": ["belt"]}
    assert said_in(after) == [{"reps_left": 0, "warm_up": False, "side": "left", "technique": ["paused"]}, {"reps_left": 3}]
    assert numbers(after) == numbers(mine) and after["logged_by"] == "claude" and after["dedupe_key"] == mine["dedupe_key"]


def test_a_start_that_was_said_stands(person):
    ok(services.log_lifts(person, {"date": DAY, "occurred_at": "2026-12-12T07:00:00+00:00", "sets": [
        {"exercise": SQUAT, "weight_kg": 100, "reps": 5}]}, "claude"))
    [mine] = entries(person)
    batch = staged(person, workout(start=START))
    assert "fills" not in shown(person, batch) and group(shown(person, batch), "duplicate")["rows"] == 1
    ok(yes(person, batch))
    assert entries(person) == [mine]


def test_what_was_given_and_taken_out_since_stays_out(person):
    imported(person, WHOLE)
    [row] = entries(person)
    ok(services.edit_entry(person, "lift_session", row["id"], {"details": {"effort": None}, "set_details": [
        {"exercise": SQUAT, "set_number": 1, "reps_left": None}, {"exercise": SQUAT, "set_number": 2, "reps_left": None}]}, "web"))
    ok(services.edit_entry(person, "lift_session", row["id"], {"sets": [  # and the sets move, each with what is out of it
        {"exercise": SQUAT, "weight_kg": 60, "reps": 5}, {"exercise": SQUAT, "weight_kg": 90, "reps": 5},
        {"exercise": SQUAT, "weight_kg": 100, "reps": 5}]}, "web"))
    [mine] = entries(person)
    batch = staged(person, WHOLE)
    assert "fills" not in shown(person, batch)
    more = {**WHOLE, "sets": [{**WHOLE["sets"][0], "rest_s": 90}, WHOLE["sets"][1]]}
    imported(person, more)  # what was never there still comes
    [after] = entries(person)
    assert said_in(after) == [{}, {}, {"side": "left", "rest_s": 90, "technique": ["paused"]}] and said_of(after) == said_of(mine)


@pytest.mark.parametrize("way", ["undo", "edit"])
def test_a_fill_the_person_took_out_stays_out(person, way):
    imported(person, workout())
    imported(person, workout(effort=7))
    [row] = entries(person)
    assert said_of(row) == {"effort": 7}
    if way == "undo":
        assert ok(services.restore_entry(person, "lift_session", row["id"], "web", undo_edit=True))["undone"]
    else:
        ok(services.edit_entry(person, "lift_session", row["id"], {"details": {"effort": None}}, "web"))
    batch = staged(person, workout(effort=7))
    assert "fills" not in shown(person, batch) and said_of(entries(person)[0]) == {}


def test_a_row_whose_source_brings_other_content_fills_and_changes_nothing(person):
    imported(person, ride(source={"id": "77"}), source="strava")
    [mine] = entries(person, Cardio)
    batch = staged(person, ride(distance=6, moving_min=28, climbed_m=120, gear=["road bike"], start=START, source={"id": "77"}),
                   source="strava")
    view = shown(person, batch)
    assert group(view, "changed")["rows"] == 1 and view["fills"] == 1
    assert "1 cardio entry already there gets its start time, time moving, climbing and gear." in view["summary"]
    ok(yes(person, batch))
    [after] = entries(person, Cardio)
    assert numbers(after) == numbers(mine) and said_of(after) == {"moving_min": 28, "climbed_m": 120, "gear": ["road bike"]}


def test_a_detail_the_entrys_own_numbers_do_not_let_it_have_is_not_given(person):
    imported(person, ride(source={"id": "77"}), source="strava")
    [row] = entries(person, Cardio)
    ok(services.edit_entry(person, "cardio_entry", row["id"], {"minutes": 20}, "web"))
    imported(person, ride(moving_min=28, effort=4, source={"id": "77"}), source="strava")
    assert said_of(entries(person, Cardio)[0]) == {"effort": 4}


def test_two_rows_of_one_entry_fill_it_once(person):
    imported(person, ride(source={"id": "77"}), source="strava")
    batch = imported(person, ride(distance=6, effort=4, source={"id": "77"}), {**ride(effort=8, climbed_m=50)}, source="strava")
    [row] = entries(person, Cardio)
    assert said_of(row) == {"effort": 4, "climbed_m": 50} and row["revision"] == 2
    undone(person, batch)
    assert said_of(entries(person, Cardio)[0]) == {}


def test_a_day_the_file_takes_is_written_whole_and_its_old_entry_is_not_filled(person):
    ok(services.log_lifts(person, {"date": DAY, "sets": [{"exercise": BENCH, "weight_kg": 60, "reps": 5}]}, "web"))
    [mine] = entries(person)
    batch = staged(person, WHOLE)
    ok(import_file.choose(person, batch, shown(person, batch)["version"], "day", DAY, "lift_session", "file"))
    view = shown(person, batch)
    assert view["writes"] == 1 and "fills" not in view
    ok(yes(person, batch))
    [after] = entries(person)
    assert after["id"] != mine["id"] and said_of(after) == {"effort": 7, "minutes": 50, "gear": ["belt"]}
    undone(person, batch)
    assert [as_it_was(x) for x in entries(person)] == [as_it_was(mine)]


def test_an_entry_changed_after_the_import_is_kept_by_the_undo(person):
    imported(person, workout(), ride())
    batch = imported(person, workout(effort=7), ride(effort=3))
    [row] = entries(person)
    ok(services.edit_entry(person, "lift_session", row["id"], {"notes": "Good one"}, "web"))
    [mine] = entries(person)
    out = undone(person, batch)
    assert (len(out["reverted"]), [m["why"] for m in out["kept"]]) == (1, ["changed"])
    assert entries(person) == [mine] and said_of(entries(person, Cardio)[0]) == {}


def test_a_filled_entry_deleted_since_is_not_read_as_replaced_by_a_later_import(person):
    ok(services.log_lifts(person, {"date": DAY, "sets": [{"exercise": BENCH, "weight_kg": 60, "reps": 5}]}, "web"))
    batch = staged(person, workout())
    ok(import_file.choose(person, batch, shown(person, batch)["version"], "day", DAY, "lift_session", "file"))
    ok(yes(person, batch))
    imported(person, workout(effort=7))
    [row] = entries(person)
    assert said_of(row) == {"effort": 7}
    ok(services.delete_entry(person, "lift_session", row["id"], "web"))
    assert [m["why"] for m in import_undo.preview(person, batch)["kept"]] == ["changed", "replaced_deleted"]


def test_a_chat_fills_by_its_own_yes_and_not_when_the_entry_changed_since(person):
    sent = {"rows": [workout()], "weight_unit": "kg"}
    ok(brought_in(person, sent))
    told = {**sent, "rows": [workout(one(reps_left=2), start=START)]}
    view = ok(services.import_entries(person, told, "claude"))
    assert view["summary"].endswith("1 workout already there gets its start time and reps left. Nothing else of it changes.")
    [row] = entries(person)
    ok(services.edit_entry(person, "lift_session", row["id"], {"notes": "Good one"}, "web"))
    [mine] = entries(person)
    late = services.import_entries(person, {**told, "dry_run": False, "token": view["token"]}, "claude")
    assert late["error"] == "proposal_expired" and entries(person) == [mine]
    done = ok(brought_in(person, told))
    assert done["summary"].startswith("No new entry: the row") and "1 workout already there got its start time" in done["summary"]
    assert said_in(entries(person)[0]) == [{"reps_left": 2}]
    with db.new_session() as s:
        assert [v.by for v in s.scalars(select(fitness_store.Revision).order_by(fitness_store.Revision.id))] == ["web", "claude"]


def test_a_count_says_how_many_get_each(person):
    days = [f"2026-12-{n:02}" for n in range(1, 13)]
    imported(person, *(workout(on=on) for on in days))
    view = shown(person, staged(person, *(workout(one(**({"reps_left": 1} if n % 3 == 0 else {})), on=on, minutes=40)
                                          for n, on in enumerate(days))))
    assert "12 workouts already there get their reps left (4) and length. Nothing else of them changes." in view["summary"]
    assert view["fills"] == 12


def made_up(r, on) -> dict:
    """A workout of random sets, some alike, half of them with something said."""
    def said(level, some):
        rows = [x for x in shapes.details_of(level) if r.random() < some]
        value = {"amount": lambda x: r.choice((x.low or 1, 5, 7.0)), "flag": lambda x: r.random() < .5,
                 "choice": lambda x: r.choice(x.states).word, "label": lambda x: r.sample(["paused", "blue band", "seat 4"], 2)}
        return {x.name: value[x.kept](x) for x in rows}
    return workout(*(one(r.choice((60, 80, 100)), r.choice((5, 8)), r.choice((SQUAT, BENCH)), **said("set", .25))
                     for _ in range(r.randint(1, 8))), on=on, **said("lift_session", .3))


def test_over_120_made_up_workouts_no_number_moves_and_nothing_said_is_lost(person):
    r, days = random.Random(24), [(datetime(2026, 12, 10) - timedelta(days=n)).date().isoformat() for n in range(120)]
    first = [made_up(r, on) for on in days]
    batch = imported(person, *first)
    before = entries(person)
    again = []
    for row in first:  # the same sets, each with other things said of it, in another order of the lifts
        other = made_up(r, row["date"])
        again.append({**other, "sets": [{**{k: x[k] for k in ("exercise", "weight", "reps")}, **{
            k: v for k, v in r.choice(other["sets"]).items() if k not in ("exercise", "weight", "reps")}} for x in row["sets"]]})
    second = imported(person, *again)
    after = entries(person)
    assert [numbers(x) for x in after] == [numbers(x) for x in before] and batch != second
    filled = 0
    for row in again:  # a lift's first set has none before it to go on from, so there it is not kept
        for lift in (SQUAT, BENCH):
            first_set = next((x for x in row["sets"] if x["exercise"] == lift), {})
            if first_set.get("same_set"):
                del first_set["same_set"]
    for was, now, row in zip(before, after, sorted(again, key=lambda x: x["date"])):
        for old, new, came in zip([said_of(was), *said_in(was)], [said_of(now), *said_in(now)],
                                  [{k: v for k, v in row.items() if k not in ("kind", "date", "sets")}, *(
                                      {k: v for k, v in x.items() if k not in ("exercise", "weight", "reps")}
                                      for x in row["sets"])]):
            assert new == {**came, **old}
            filled += new != old
    assert filled > 100
    undone(person, second)
    assert [as_it_was(x) for x in entries(person)] == [as_it_was(x) for x in before]


# ---------------------------------------------------------------- written in parts

@pytest.fixture
def in_parts(monkeypatch):
    monkeypatch.setattr(import_parts, "SMALL_ROWS", 1)
    monkeypatch.setattr(import_parts, "PART_ENTRIES", 3)
    monkeypatch.setattr(import_parts, "UNDO_PART", 2)


def test_a_file_in_parts_writes_and_fills_and_is_undone_whole(person, in_parts):
    days = [f"2026-12-{n:02}" for n in range(1, 11)]
    imported(person, *(workout(on=on) for on in days), ride(on=days[0], source={"id": "1"}), source="strava")
    before, rides = entries(person), entries(person, Cardio)
    rows = [*(workout(one(reps_left=n % 3), on=on, minutes=40, start=f"{on}T18:30:00+00:00") for n, on in enumerate(days)),
            ride(on=days[0], effort=5, source={"id": "1"}), ride(on=days[0], minutes=60, effort=6, source={"id": "2"}),
            workout(one(reps_left=1), on="2026-12-11", effort=8)]
    batch = staged(person, *rows, source="strava")
    import_parts.run_until_idle()
    view = shown(person, batch)
    assert (view["writes"], view["fills"]) == (2, 11)
    ok(yes(person, batch))
    import_parts.run_until_idle()
    with db.new_session() as s:
        run = s.get(import_store.Run, (person, batch))
        assert (run.state, run.review_parts, run.entries_written) == ("done", 0, 2) and run.parts_total > 3
    after = entries(person)
    assert [said_in(x) for x in after] == [[{"reps_left": n % 3}] for n in range(10)] + [[{"reps_left": 1}]]
    assert [said_of(x) for x in after] == [{"minutes": 40}] * 10 + [{"effort": 8}]
    assert [said_of(x) for x in entries(person, Cardio)] == [{"effort": 5}, {"effort": 6}]
    assert [numbers(x) for x in after[:10]] == [numbers(x) for x in before]
    assert shown(person, batch)["filled"] == 11
    undone(person, batch)
    assert [as_it_was(x) for x in entries(person)] == [as_it_was(x) for x in before]
    assert [as_it_was(x) for x in entries(person, Cardio)] == [as_it_was(x) for x in rides]


def test_a_day_changed_after_the_preview_is_left_as_it_is(person, in_parts):
    days = ["2026-12-01", "2026-12-02", "2026-12-03"]
    imported(person, *(workout(on=on) for on in days))
    batch = staged(person, *(workout(on=on, effort=7) for on in days))
    import_parts.run_until_idle()
    version = shown(person, batch)["version"]
    ok(services.edit_entry(person, "lift_session", entries(person)[1]["id"], {"details": {"effort": 3}}, "web"))
    ok(import_file.confirm(person, batch, version))
    import_parts.run_until_idle()
    assert [said_of(x)["effort"] for x in entries(person)] == [7, 3, 7]
    [left] = shown(person, batch)["progress"]["review"]
    assert left["why"] == "You changed this day."


def test_a_plan_that_only_fills_waits_for_no_room(person, in_parts, monkeypatch):
    imported(person, *(workout(on=f"2026-12-0{n}") for n in range(1, 6)))
    monkeypatch.setattr(imports, "IMPORT_LIMIT", 2)  # 5 were imported in the last 24 hours
    batch = staged(person, *(workout(on=f"2026-12-0{n}", effort=7) for n in range(1, 6)))
    import_parts.run_until_idle()
    ok(yes(person, batch))
    import_parts.run_until_idle()
    assert [said_of(x) for x in entries(person)] == [{"effort": 7}] * 5


def test_what_is_not_written_yet_is_in_the_export_with_what_is_said_of_it(person, in_parts):
    batch = staged(person, workout(one(reps_left=2), effort=7, start=START), workout(on="2026-12-13"))
    import_parts.run_until_idle()
    version = shown(person, batch)["version"]
    ok(import_file.confirm(person, batch, version))
    rows = round_trip.table(ok(export.export_data(person))["files"]["import_unwritten.csv"])
    first = json.loads(rows[0]["values"])
    assert first["sets"][0]["reps_left"] == 2 and (first["effort"], first["original_time"]) == (7, START)
    assert set(json.loads(rows[1]["values"])) == {"sets"}
    import_parts.run_until_idle()


# ---------------------------------------------------------------- Spotter's own export

def train(d, zone: str, every: int):
    """Workouts and runs over the days of a person: half of them with something said, some with a start, in the zone they
    trained in, and words that hold the marks a cell is parted and quoted by. Returns {a start said by a clock on another day
    than the entry's: the same moment by the clock where they trained}, as the page sends it."""
    moved = {}
    r = random.Random(f"{zone}:{every}")
    words = ["paused", "blue band", "seat 4; pin 12", 'the "old" bar', "=belt", "Größe 5"]
    for n in range(0, 40 * every, every):
        whole = r.random() < .5
        at = datetime.combine(ago(n), datetime.min.time(), tzinfo=import_file.users.zone_for(zone)) + timedelta(
            hours=r.randint(1, 23), minutes=r.randint(0, 59))
        said = at if r.random() < .7 else at.astimezone(timezone.utc)  # as it was said, or in UTC on whatever day that is
        when = {"occurred_at": at.astimezone(timezone.utc), "original_time": said.isoformat()} if r.random() < .6 else {}
        if when and said.date() != ago(n):
            moved[said.isoformat()] = at.isoformat()
        session = d.lift(ago(n), (SQUAT, 100, 5), (SQUAT, 90, 8), (BENCH, 60 + n % 7, 5), notes="'Good" if whole else "")
        run = d.cardio(ago(n), RUN, 30 + n % 5, 5)
        run.speed_kmh = round(5 / run.minutes * 60, 2)  # as the site keeps one with a distance
        for row in (session, run):
            row.zone = zone
            for name, value in when.items():
                setattr(row, name, value)
        if whole:
            session.details = details.dump({"effort": 7.5, "minutes": 50 + n % 9, "gear": r.sample(words, 2)})
            run.details = details.dump({"effort": n % 11, "moving_min": 28.5, "climbed_m": 304.8, "gear": [r.choice(words)],
                                        "route": ["river loop"], "match": ["Sam", "league"], "result": ["drew"]})
            session.sets[0].details = details.dump({"warm_up": True, "side": "left", "rest_s": 0})
            session.sets[2].details = details.dump({"reps_left": n % 5 / 2, "warm_up": False, "rest_s": 90,
                                                    "technique": r.sample(words, 3), "setup": r.sample(words, 5)})
    d.save()
    return moved


# What was said of a day, and the targets had: no entry, and the page says of each file that it is not imported
NOT_ENTRIES = {"day_facts.csv": "Not imported: what you said of a day", "target_changes.csv": "Not imported: the daily targets"}


@needs_node
@pytest.mark.parametrize("who", PEOPLE, ids=lambda who: who.__name__)
def test_an_export_of_each_person_brought_into_an_empty_account_and_out_again_is_the_same(site, make_user, tmp_path, who):
    client, _, uid, _ = site
    d = Diary(make_user(time_zone="UTC").id)
    who(d)
    for row in d.rows:
        if isinstance(row, fitness_store.FoodLog):
            row.source = "you_said"  # a word the site writes: the reader takes no other
    d.save()
    zones = who.__name__ == "crosses_zones"
    moved = train(d, "America/New_York" if zones else "UTC", 80 if who is ten_years else 1) if who not in (
        nothing, one_entry) else {}
    assert bool(moved) == zones
    first = ok(export.export_data(d.uid))["files"]
    home = "Asia/Tokyo" if zones else "UTC"
    ok(services.update_settings(uid, {"time_zone": home}, "web"))
    script = Script(client, uid, tmp_path)
    script.zone = home
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in first.items():
            z.writestr(name, text)
    if who is nothing:
        assert not script.read(out.getvalue(), name="export.zip")["sent"]
    else:
        batch, view = send(script, out.getvalue(), name="export.zip")
        assert group(view, "invalid")["rows"] == 0, view["groups"]
        say_yes(script, batch, view)
    second = ok(export.export_data(uid))["files"]
    page_says = script.read(out.getvalue(), name="export.zip")["said"]
    assert any(x.startswith("Used with lift_sets.csv: when each workout began") for x in page_says)
    assert any(x.startswith("Used with cardio_entries.csv: when each entry began") for x in page_says)
    for name, words in NOT_ENTRIES.items():
        assert any(x.startswith(words) for x in page_says)
        first.pop(name), second.pop(name)
    for name in ("lift_session_metadata.csv", "cardio_metadata.csv"):
        for said, at in moved.items():
            first[name] = first[name].replace(f",{said},{said},", f",{said},{at},")
    for files in (first, second):  # and the archive's list of its files, each compared by itself
        files["manifest.csv"] = "\n".join(x for x in files["manifest.csv"].splitlines() if not any(n in x for n in NOT_ENTRIES))
    assert "\n".join(round_trip.differences(first, second)) == ""
    held, came = (round_trip.table(files["lift_session_metadata.csv"]) for files in (first, second))
    assert [x["original_time"] for x in came if x["original_time"]] != [] or who in (nothing, one_entry)
    assert len(held) == len(came)


@needs_node
def test_a_metadata_file_without_its_entries_is_said_to_be_left_out(site, tmp_path):
    client, _, uid, _ = site
    script = Script(client, uid, tmp_path)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("cardio_metadata.csv", "id,occurred_at,original_time,zone,revision\n7,,,UTC,1\n")
        z.writestr("bodyweight.csv", "id,date,kg,logged_by,created_at,updated_at,deleted_at\n1,2026-12-12,80,web,,,\n")
    answer = script.read(out.getvalue(), name="export.zip")
    assert any(x.startswith("Left out: When each cardio entry began") for x in answer["said"])
    assert {x["reason"]: x["rows"] for x in answer["sent"]["left_out"]} == {
        "When each cardio entry began: used only with cardio_entries.csv of the same folder": 1}
