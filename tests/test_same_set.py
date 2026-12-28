"""A drop set and a rest-pause are one set with parts: one number, 1 in every count of sets, all of it in the volume, and one
line in every answer (contract figures-phase-2.md, the note of 2026-12-28). Synthetic data only; no network."""
import csv
import io
import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app import db, lifting, services
from app.models import User
from app.services import areas, fields, import_file, lifts
from tests.test_day_facts import ago, send  # noqa: F401 - fixture
from tests import test_end_review_import as import_review
from tests.test_details_kept import BENCH, ROW, edited, logged, ok, one, stands, uid, undone  # noqa: F401 - fixture
from tests.test_end_review_import import needs_node, page  # noqa: F401 - fixture
from tests.test_import_script_details import HEVY
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

ON = {"same_set": True}
DROPS = [one(80, 8), one(80, 8), one(80, 8, {"technique": ["drop set"]}), one(60, 6, ON), one(40, 8, ON)]


def goes_on(entry) -> list[bool]:
    return [bool(row[-1].get("same_set")) for row in stands(entry)]


def told(uid, entry) -> list[tuple]:
    """The sets of an entry as an answer gives them: (number, kg)."""
    out = services.get_log(uid)
    session = next(x for day in out["days"] for x in day["sessions"] if x["id"] == entry)
    return [(x["set_number"], x["weight_kg"]) for x in session["sets"]]


# ---------------------------------------------------------------- the rule itself

def row(lift, n, *, on=False, **said):
    return SimpleNamespace(exercise=lift, number=n, details={**(ON if on else {}), **said})


def test_a_part_is_of_the_last_set_of_its_own_lift_and_the_next_set_is_the_next_number():
    rows = [row("a", 1), row("a", 2), row("b", 1), row("a", 3, on=True), row("a", 4, on=True), row("a", 5), row("b", 2)]
    assert [[x.number for x in whole] for whole in lifting.whole(rows)] == [[1], [2, 3, 4], [1], [5], [2]]
    assert lifting.numbers((x.exercise, x.number, x.details) for x in rows) == [1, 2, 1, 2, 2, 3, 2]


def test_a_part_with_nothing_before_it_is_a_set():
    assert [len(whole) for whole in lifting.whole([row("a", 1, on=True), row("a", 2, on=True)])] == [2]
    assert lifting.numbers([("a", 1, ON), ("a", 2, {})]) == [1, 2]


def test_a_workout_with_no_drop_keeps_every_number_it_has_a_gap_too():
    assert lifting.numbers([("a", 1, {}), ("a", 4, {}), ("b", 2, {})]) == [1, 4, 2]


@pytest.mark.parametrize("said, counts, works", [
    ({}, 1, 1), (ON, 0, 1), ({"warm_up": True}, 0, 0), ({**ON, "warm_up": True}, 0, 0), ({"side": "left"}, 0.5, 0.5),
    ({**ON, "side": "left"}, 0, 0.5)])
def test_a_part_is_in_the_volume_and_in_no_count_of_sets(said, counts, works):
    x = SimpleNamespace(details=said)
    assert (lifting.counts(x), lifting.share(x)) == (counts, works)
    assert (fields.set_count(said), fields.set_share(said)) == (counts, works)


# ---------------------------------------------------------------- logged and read

def test_the_owners_sketch_reads_as_3_sets_with_the_third_in_3_parts(uid):
    out = ok(logged(uid, *DROPS, one(70, 8)))
    assert out["summary"].startswith("Bench Press 2 × 8 at 80 kg; 80 kg × 8, then 60 × 6, then 40 × 8, drop set; 1 × 8 at 70 kg")
    entry = out["session_id"] if "session_id" in out else out["id"]
    assert told(uid, entry) == [(1, 80), (2, 80), (3, 80), (3, 60), (3, 40), (4, 70)]
    assert [n for _, n, *_ in stands(entry)] == [1, 2, 3, 4, 5, 6]  # each row has a number of its own in the store


def test_a_page_or_a_card_gets_each_set_with_its_parts_and_its_words():
    rows = [{"exercise": BENCH, "set_number": n, "weight_kg": kg, "reps": reps, "time_s": None, "distance_m": None, "details": said}
            for n, kg, reps, said in ((1, 40, 8, {"warm_up": True}), (2, 80, 8, {"technique": ["drop set"]}), (2, 60, 6, ON),
                                      (2, 40, 8, {**ON, "reps_left": 0}))]
    warm, drop = lifts.whole_sets(rows)
    assert (warm["set_number"], warm["said"], warm["text"]) == (1, "", "Set 1: 40 kg × 8, warm-up")
    assert (drop["set_number"], drop["said"]) == (2, "drop set")
    assert drop["text"] == "Set 2, drop set: 80 kg × 8, then 60 × 6, then 40 × 8, 0 reps left"
    assert [x["words"] for x in drop["parts"]] == ["80 kg × 8", "60 kg × 6", "40 kg × 8, 0 reps left"]
    assert [x["weight_kg"] for x in drop["parts"]] == [80, 60, 40]


def test_the_first_row_of_a_lift_is_never_a_part_and_another_lift_between_parts_nothing(uid):
    out = ok(logged(uid, one(60, 6, ON), one(60, 10, lift=ROW), one(50, 6, ON)))
    entry = out.get("session_id") or out["id"]
    assert goes_on(entry) == [False, False, True] and told(uid, entry) == [(1, 60), (1, 60), (1, 50)]


def test_a_drop_added_later_goes_on_from_the_last_set_there_is(uid):
    entry = (out := ok(logged(uid, one(80, 8)))).get("session_id") or out["id"]
    ok(logged(uid, one(60, 6, ON)))
    assert goes_on(entry) == [False, True] and told(uid, entry) == [(1, 80), (1, 60)]


# ---------------------------------------------------------------- counted once, all of it in the volume

def test_the_week_the_muscle_and_the_volume(uid):
    ok(logged(uid, *DROPS))
    today = date.today()
    with db.new_session() as s:
        user = s.get(User, uid)
        rows = areas.sets(s, user, today - timedelta(3), today + timedelta(1), today=today)
        assert [x["share"] for x in rows] == [1, 1, 1]
        (session,) = fields.load_sessions(s, user, today - timedelta(3), today + timedelta(1))
        assert fields._sets_counted(session) == 3
        assert fields._sets_volume(session) == 80 * 8 * 3 + 60 * 6 + 40 * 8
        assert [x["set_number"] for x in fields.load_sets(s, user, today - timedelta(3), today + timedelta(1))] == [1, 2, 3, 3, 3]


def test_drops_logged_as_sets_of_their_own_before_this_stay_so(uid):
    drop = {"technique": ["drop set"]}
    entry = (out := ok(logged(uid, one(80, 8, drop), one(60, 6, drop), one(40, 8, drop)))).get("session_id") or out["id"]
    assert told(uid, entry) == [(1, 80), (2, 60), (3, 40)]


# ---------------------------------------------------------------- edits, deletes and undos

def drop_session(uid) -> int:
    out = ok(logged(uid, *DROPS, one(70, 8)))
    return out.get("session_id") or out["id"]


def test_taking_out_the_first_part_makes_the_next_one_the_set(uid):
    entry = drop_session(uid)
    ok(edited(uid, entry, {"sets": [one(80, 8), one(80, 8), one(60, 6), one(40, 8), one(70, 8)]}))
    assert told(uid, entry) == [(1, 80), (2, 80), (3, 60), (3, 40), (4, 70)]
    undone(uid, entry)
    assert told(uid, entry) == [(1, 80), (2, 80), (3, 80), (3, 60), (3, 40), (4, 70)]


def test_taking_out_the_whole_drop_set_leaves_no_part_on_the_set_before_it(uid):
    entry = drop_session(uid)
    ok(edited(uid, entry, {"sets": [one(80, 8), one(80, 8), one(70, 8)]}))
    assert told(uid, entry) == [(1, 80), (2, 80), (3, 70)] and not any(goes_on(entry))


def test_a_list_read_and_sent_back_with_one_number_put_right_keeps_the_drop_set(uid):
    entry = drop_session(uid)
    sent = [one(kg, reps, set_number=n) for n, kg, reps in
            ((1, 80, 8), (2, 80, 8), (3, 80, 8), (3, 60, 7), (3, 40, 8), (4, 70, 8))]
    ok(edited(uid, entry, {"sets": sent}))
    assert told(uid, entry) == [(1, 80), (2, 80), (3, 80), (3, 60), (3, 40), (4, 70)]


def test_what_is_said_of_set_4_is_said_of_the_set_told_as_4(uid):
    entry = drop_session(uid)
    ok(edited(uid, entry, {"set_details": [{"exercise": BENCH, "set_number": 4, "reps_left": 1}]}))
    assert [row[-1].get("reps_left") for row in stands(entry)] == [None] * 5 + [1]
    ok(edited(uid, entry, {"set_details": [{"exercise": BENCH, "set_number": 4, **ON}]}))
    assert told(uid, entry)[-1] == (3, 70)
    ok(edited(uid, entry, {"set_details": [{"exercise": BENCH, "set_number": 1, **ON}]}))  # nothing is before it
    assert not goes_on(entry)[0]


# ---------------------------------------------------------------- through the app's own function, and a set that waits

def log(send, parts, **more):
    return send("log", kind="lifts", date=ago(0), parts=parts, **more)


def part(kg, reps, n=None, **said):
    return {"movement": "bench press", "weight_kg": kg, "reps": reps, **({"set_number": n} if n else {}), **said}


def test_a_numbered_drop_set_said_twice_is_written_once_and_its_next_part_is_added(send):
    first = [part(80, 8, 1), part(60, 6, 1, **ON), part(60, 6, 1, **ON)]
    entry = ok(log(send, [{"movement": "squat", "weight_kg": 60, "reps": 5}], key="the-start"))["id"]
    ok(log(send, first, key="the-first-call", details={"session_id": entry}))
    again = ok(log(send, first, key="the-same-again", details={"session_id": entry}))
    assert again["duplicate"] is True
    ok(log(send, [part(40, 8, 1, **ON)], key="one-more-part", details={"session_id": entry}))
    ok(log(send, [part(70, 8, 2)], key="the-next-set", details={"session_id": entry}))
    session = send("get_log", date=ago(0))["days"][0]["sessions"][0]
    assert [(x["set_number"], x["weight_kg"]) for x in session["sets"][1:]] == [(1, 80), (1, 60), (1, 60), (1, 40), (2, 70)]


def test_the_parts_of_a_set_that_waits_wait_with_it_and_are_saved_with_it(send):
    ok(send("log", kind="lifts", date=ago(9), parts=[part(60, 5)]))
    out = ok(log(send, [part(60, 5), part(160, 5), part(60, 6, **ON), part(62, 5)]))
    session = send("get_log", date=ago(0))["days"][0]["sessions"][0]
    assert [x["weight_kg"] for x in session["sets"]] == [60, 62] and not any(x.get("details") for x in session["sets"])
    last = session["sets"][-1]["set_number"]  # the next set goes on from the number the person is told
    ok(log(send, [part(64, 5, last + 1)], details={"session_id": session["id"]}))
    assert json.dumps(out["held"]).count("far above") == 1
    ok(send("log", **out["held"][0]["log_if_yes"]))
    session = send("get_log", date=ago(0))["days"][0]["sessions"][0]
    assert sorted(x["weight_kg"] for x in session["sets"]) == [60, 60, 62, 64, 160]
    assert len({x["set_number"] for x in session["sets"]}) == 4
    heavy = next(x["set_number"] for x in session["sets"] if x["weight_kg"] == 160)
    assert [x["set_number"] for x in session["sets"] if x.get("details", {}).get("same_set")] == [heavy]


def test_the_export_gives_each_part_its_sets_number(uid):
    drop_session(uid)
    rows = list(csv.DictReader(io.StringIO(services.export_data(uid)["files"]["lift_sets.csv"])))
    assert [x["set_number"] for x in rows] == ["1", "2", "3", "3", "3", "4"]
    assert [bool(x["same_set"]) for x in rows] == [False, False, False, True, True, False]


# ---------------------------------------------------------------- Hevy's file

HEVY_FILE = HEVY + "".join(
    f'Push Day,"12 Dec 2026, 18:30","12 Dec 2026, 19:40",,{lift},{superset},,{k},{kind},{kg},{reps},,,\n' for lift, superset, k, kind, kg, reps in (
        ("Bench Press (Barbell)", "", 0, "normal", 80, 8), ("Bench Press (Barbell)", "", 1, "dropset", 60, 6),
        ("Bench Press (Barbell)", "", 2, "dropset", 40, 8), ("Squat (Barbell)", 1, 0, "dropset", 100, 5)))


@needs_node
def test_hevys_drop_set_and_superset_go_on_the_set_and_a_file_said_again_adds_nothing(page):
    [row] = page.sent(HEVY_FILE)["rows"]
    said = [{k: x[k] for k in ("same_set", "technique") if k in x} for x in row["sets"]]
    drop = {"same_set": True, "technique": ["drop set"]}
    assert said[:3] == [{}, drop, drop] and "notes" not in row
    assert said[3]["same_set"] is True and sorted(said[3]["technique"]) == ["drop set", "superset 1"]
    batch, view = import_review.send(page, HEVY_FILE)
    import_review.say_yes(page, batch, view)
    [session] = ok(services.get_log(page.uid, date="2026-12-12"))["days"][0]["sessions"]
    assert [x["set_number"] for x in session["sets"]] == [1, 1, 1, 1]
    assert [bool(x.get("details", {}).get("same_set")) for x in session["sets"]] == [False, True, True, False]
    batch, view = import_review.send(page, HEVY_FILE)
    assert view["writes"] == 0 and view.get("fills", 0) == 0


def test_a_files_preview_says_a_drop_set_is_one_set():
    row = {"kind": "lift_session", "date": "2026-12-12", "sets": [
        {"exercise": BENCH, "weight_kg": kg, "reps": 8, "details": said} for kg, said in ((80, {}), (60, ON), (40, ON))]}
    assert "lift session, 1 set, heaviest 80 kg" in import_file._line(row, date(2026, 12, 28))
