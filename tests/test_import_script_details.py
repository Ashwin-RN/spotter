"""The details of a set, a workout and a cardio entry (docs/contracts/figures-phase-2.md, 2c, 2d and 2g) as the import
page's own script reads them from a file and sends them. The script runs in node on made-up files; nothing is posted:
the server's half of these names comes in a package of its own."""

import base64
import io
import json
import re
import subprocess
import zipfile

import pytest

from tests.test_import_script import NODE, ROOT, Page, pytestmark  # noqa: F401 - the skip where node is missing
from tests.test_rebirth_memory import person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

FIXTURES = ROOT / "tests/fixtures/imports"
ON_A_SET = ("reps_left", "warm_up", "side", "rest_s", "technique", "setup")
ON_A_WORKOUT = ("start", "minutes", "effort", "gear")
ON_CARDIO = ("start", "effort", "moving_min", "climbed_m", "gear", "route", "match", "result")
HEVY = ("title,start_time,end_time,description,exercise_title,superset_id,exercise_notes,set_index,set_type,weight_kg,"
        "reps,distance_km,duration_seconds,rpe\n")
KEEP_WARMUPS = ("option-warmups-0", False)


class Script(Page):
    zone = "Asia/Kolkata"

    def read(self, data, *chosen, name="log.csv", saved=()):
        """A file, as text or bytes, read in the person's zone: {said, controls, problem, sent, missing}."""
        cases, out = self.folder / "cases.json", self.folder / "out.json"
        raw = data if isinstance(data, bytes) else data.encode()
        cases.write_text(json.dumps([{"id": 1, "name": name, "b64": base64.b64encode(raw).decode(), "set": chosen,
                                      "zone": self.zone, "saved": list(saved)}]), encoding="utf-8")
        done = subprocess.run([NODE, str(ROOT / "tests/import_script/drive.js"), str(ROOT / "app/static/import.js"),
                               str(self.names), str(cases), str(out)], capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr[-2000:]
        [answer] = json.loads(out.read_text(encoding="utf-8"))
        assert not answer["missing"], answer["missing"]
        return answer

    def sent(self, data, *chosen, **more) -> dict:
        answer = self.read(data, *chosen, **more)
        assert answer["sent"], (answer["problem"], answer["controls"])
        return answer["sent"]


@pytest.fixture
def script(site, tmp_path):
    return Script(site[0], site[2], tmp_path)


def held(item: dict, names) -> dict:
    return {k: item[k] for k in names if k in item}


def hevy(*sets, start="12 Dec 2026, 18:30", end="12 Dec 2026, 19:40") -> str:
    """A Hevy file of one workout. sets: (set_type, rpe), each of the squat at 100 kg for 5."""
    return HEVY + "".join(f'Leg Day,"{start}","{end}",,Back Squat,,,{k},{kind},100,5,,,{rpe}\n'
                          for k, (kind, rpe) in enumerate(sets))


def lifts(head: str, *rows) -> str:
    return f"Date,Exercise,Weight (kg),Reps,{head}\n" + "".join(f"2026-12-01,Back Squat,100,5,{r}\n" for r in rows)


def rides(head: str, *rows) -> str:
    return f"Date,Activity,Minutes,{head}\n" + "".join(f"2026-12-01,Outdoor Run,30,{r}\n" for r in rows)


def lift_fields(*names):
    return (("kind-0", "lift"), *((f"field-0-{k}", n) for k, n in enumerate(names, 4)))


def ride_fields(*names):
    return (("kind-0", "cardio"), *((f"field-0-{k}", n) for k, n in enumerate(names, 3)))


# ---------------------------------------------------------------- Hevy

def test_hevys_times_are_the_workouts_start_and_length(script):
    [row] = script.sent(hevy(("normal", ""), ("normal", "")))["rows"]
    assert row == {"kind": "lift_session", "date": "2026-12-12", "start": "2026-12-12T18:30:00+05:30", "minutes": 70,
                   "sets": [{"exercise": "Back Squat", "weight": "100", "reps": "5", "times": 2}]}


@pytest.mark.parametrize("rpe, left", [("10", 0), ("9.5", 0.5), ("9", 1), ("8", 2), ("7", 3)])
def test_rpe_from_7_up_is_reps_left(script, rpe, left):
    [row] = script.sent(hevy(("normal", rpe)))["rows"]
    assert held(row["sets"][0], ON_A_SET) == {"reps_left": left} and "notes" not in row


@pytest.mark.parametrize("rpe", ["6.5", "6", "10.5", "8.2", "hard", "8-9"])
def test_an_rpe_that_is_no_count_stays_in_the_note_and_is_said(script, rpe):
    body = script.sent(hevy(("normal", rpe), ("normal", "9")))
    [row] = body["rows"]
    assert [held(x, ON_A_SET) for x in row["sets"]] == [{}, {"reps_left": 1}]
    assert row["notes"] == f"rpe, Back Squat: set 1 {rpe}"
    assert f"rpe: 1 row keeps it in the note as written, such as {rpe}. It takes 7 to 10, in halves." in body["read_as"]


def test_a_set_type_says_a_warm_up_or_no_reps_left_and_a_drop_set_goes_on_from_its_set(script):
    text = hevy(("warmup", ""), ("normal", ""), ("failure", ""), ("dropset", ""))
    [row] = script.sent(text, KEEP_WARMUPS)["rows"]
    assert [held(x, ON_A_SET) for x in row["sets"]] == [{"warm_up": True}, {}, {"reps_left": 0},
                                                         {"technique": ["drop set"]}]
    assert [x.get("same_set") for x in row["sets"]] == [None, None, None, True]
    assert "notes" not in row  # said on the set itself, so the note says nothing of it
    body = script.sent(text)  # the choice as it was: warm-ups left out
    assert body["left_out"] == [{"reason": "Warm-up sets", "rows": 1}] and len(body["rows"][0]["sets"]) == 3


def test_a_failure_beside_another_count_keeps_both_words(script):
    body = script.sent(hevy(("failure", "9"), ("failure", "10")))
    [row] = body["rows"]
    assert [held(x, ON_A_SET) for x in row["sets"]] == [{"reps_left": 0}] and row["sets"][0]["times"] == 2
    assert row["notes"] == "rpe, Back Squat: set 1 9"
    assert any("Another column of the row says it otherwise" in x for x in body["read_as"])


@pytest.mark.parametrize("end, minutes", [("12 Dec 2026, 18:31", 1), ("13 Dec 2026, 04:30", 600), ("12 Dec 2026, 18:30", None),
                                          ("13 Dec 2026, 04:31", None), ("12 Dec 2026, 18:00", None), ("soon", None)])
def test_a_length_outside_1_to_600_minutes_is_never_sent(script, end, minutes):
    [row] = script.sent(hevy(("normal", ""), end=end))["rows"]
    assert row.get("minutes") == minutes and row["start"] == "2026-12-12T18:30:00+05:30"
    assert ("notes" in row) == (minutes is None)


def test_two_workouts_of_one_day_each_get_their_own_times(script):
    text = hevy(("normal", "")) + hevy(("normal", ""), start="12 Dec 2026, 07:00", end="12 Dec 2026, 07:45")[len(HEVY):]
    rows = script.sent(text)["rows"]
    assert sorted((r["start"][11:16], r["minutes"]) for r in rows) == [("07:00", 45), ("18:30", 70)]


def test_a_workout_past_60_sets_says_its_times_once(script):
    rows = script.sent(hevy(*[("normal", "8")] * 70))["rows"]
    assert [held(r, ON_A_WORKOUT) for r in rows] == [{"start": "2026-12-12T18:30:00+05:30", "minutes": 70}, {}]
    assert all(x["reps_left"] == 2 for r in rows for x in r["sets"])


def test_a_ride_among_a_workouts_sets_takes_none_of_the_workouts_details(script):
    body = script.sent((FIXTURES / "hevy_workouts.csv").read_bytes())
    ride = next(r for r in body["rows"] if r["kind"] == "cardio_entry")
    assert not held(ride, ON_CARDIO) and ride["minutes"] == 15
    assert any("the workout's own start, length, effort and gear are not sent with them" in x for x in body["read_as"])


def test_a_set_kept_as_cardio_holds_its_rpe_in_the_note_as_before(script):
    [ride] = script.sent(HEVY + 'Ride,"12 Dec 2026, 18:30","12 Dec 2026, 19:40",,Cycling,,,0,normal,,,3.5,900,8\n')["rows"]
    assert ride["notes"] == "rpe: 8" and "reps_left" not in ride


def test_a_mapping_saved_before_details_takes_them_and_one_saved_since_is_the_persons(script):
    text = hevy(("normal", "8"))
    mapping = script.sent(text)["mappings"][0]
    assert mapping["options"] == {"warmups": True, "details": True}
    before = {**mapping, "options": {"warmups": True}, "fields": [
        {"start": "date", "end": "skip", "rpe": "keep_note"}.get(f, f) for f in mapping["fields"]]}
    [row] = script.sent(text, saved=[before])["rows"]
    assert (row["start"][11:16], row["minutes"], row["sets"][0]["reps_left"]) == ("18:30", 70, 2)
    theirs = {**mapping, "fields": ["skip" if f in ("end", "rpe") else f for f in mapping["fields"]]}
    [row] = script.sent(text, saved=[theirs])["rows"]
    assert "minutes" not in row and "reps_left" not in row["sets"][0]


# ---------------------------------------------------------------- Strava

def test_strava_gives_its_start_moving_time_climbing_and_gear_and_still_says_check_the_columns(script):
    text = (FIXTURES / "strava_activities.csv").read_text(encoding="utf-8-sig").replace("Private note text,,", "Private note text,blue Pegasus,", 1)
    first, second = script.sent(text, ("unit-distance_unit", "km"))["rows"]
    assert held(first, ON_CARDIO) == {"start": "2026-12-14T06:12:45Z", "moving_min": pytest.approx(1790 / 60),
                                      "climbed_m": 35, "gear": ["blue Pegasus"]}
    assert held(second, ON_CARDIO) == {"start": "2026-12-15T17:40:00Z", "moving_min": pytest.approx(3500 / 60), "climbed_m": 120}
    source = (ROOT / "app/static/import.js").read_text(encoding="utf-8")
    assert re.search(r'id: "strava_activities".*verified: false', source)


# ---------------------------------------------------------------- a Spotter export

SETS = "session_id,exercise,set_number,weight_kg,reps,time_s,distance_m,reps_left,warm_up,side,rest_s,technique,setup\n"
SESSIONS = "id,date,notes,logged_by,deleted_at,effort,minutes,gear\n"
CARDIO = ("id,date,exercise,minutes,distance_km,notes,deleted_at,effort,moving_min,climbed_m,gear,route,match,result\n")


def test_a_spotter_export_gives_back_every_detail(script):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("lift_sets.csv", SETS + "11,Back Squat,1,60,5,,,,True,,,,\n"
                   "11,Back Squat,2,100,5,,,1.5,False,left,180,paused; close grip,seat 4\n11,Back Squat,3,100,5,,,,,,,,\n")
        z.writestr("lift_sessions.csv", SESSIONS + "11,2026-12-11,,web,,7.5,50,belt\n")
        z.writestr("cardio_entries.csv", CARDIO + "7,2026-12-13,Outdoor Run,30,5,,,6,28.5,300,blue Pegasus,river loop,Sam; league,won\n"
                   "8,2026-12-14,Outdoor Run,30,5,,,,,,,,,\n")
    rows = script.sent(out.getvalue(), name="export.zip")["rows"]
    [session] = [r for r in rows if r["kind"] == "lift_session"]
    assert held(session, ON_A_WORKOUT) == {"effort": 7.5, "minutes": 50, "gear": ["belt"]}
    assert [held(x, ON_A_SET) for x in session["sets"]] == [
        {"warm_up": True}, {"reps_left": 1.5, "warm_up": False, "side": "left", "rest_s": 180,
                            "technique": ["paused", "close grip"], "setup": ["seat 4"]}, {}]
    assert [held(r, ON_CARDIO) for r in rows if r["kind"] == "cardio_entry"] == [
        {"effort": 6, "moving_min": 28.5, "climbed_m": 300, "gear": ["blue Pegasus"], "route": ["river loop"],
         "match": ["Sam", "league"], "result": ["won"]}, {}]


# ---------------------------------------------------------------- any other file: each detail is a choice of a column

LONG = "x" * 65
SET_CELLS = [
    ("reps_left", "0", 0), ("reps_left", "10", 10), ("reps_left", '"1,5"', 1.5), ("reps_left", "10.5", None), ("reps_left", "-1", None),
    ("reps_left", "1.2", None), ("warmup", "yes", True), ("warmup", "0", False), ("warmup", "maybe", None),
    ("side", "Left", "left"), ("side", "R", "right"), ("side", "both", ""), ("side", "up", None),
    ("rest_s", "0", 0), ("rest_s", "3600", 3600), ("rest_s", "3601", None), ("rest_s", "3 min", 180), ("rest_s", "2:30", 150),
    ("technique", "paused;Paused; no touch", ["Paused", "no touch"]), ("technique", '"a;b;c;d;e;f"', None),
    ("setup", LONG, None), ("setup", LONG[1:], [LONG[1:]]),
]
RIDE_CELLS = [
    ("effort", "0", 0), ("effort", "10", 10), ("effort", "11", None), ("moving_min", "30", 30), ("moving_min", "0", None),
    ("moving_min", "31", None), ("moving_min", "0:28:30", 28.5), ("moving_s", "1500", 25), ("moving_s", "1801", None),
    ("climbed_m", "20000", 20000), ("climbed_m", "20001", None), ("climbed_m", "1000 ft", 304.8), ("climbed_m", "-5", None),
    ("route", "river loop", ["river loop"]), ("match", "Sam; doubles", ["Sam", "doubles"]), ("result", "Win", ["won"]),
    ("result", "drew", ["drew"]), ("result", "abandoned", None), ("start", "7:05 PM", "2026-12-01T19:05:00+05:30"),
    ("start", "2026-12-01 06:00", "2026-12-01T06:00:00+05:30"), ("start", "early", None),
]
AS = {"warmup": "warm_up", "moving_s": "moving_min"}


def check(body, item, notes, field, value, cell):
    """One cell read: its value where it reads, else the cell in the note and said, and the row still sent."""
    name = AS.get(field, field)
    assert body["left_out"] == []
    if value is None:
        assert name not in item and cell in notes and any(x.startswith("Mine: 1 row keeps it in the note") for x in body["read_as"])
    else:
        assert (item.get(name) == value and type(item[name]) is type(value)) if value != "" else name not in item
        assert not notes


@pytest.mark.parametrize("field, cell, value", SET_CELLS)
def test_each_detail_of_a_set_is_read_from_the_column_picked_for_it(script, field, cell, value):
    chosen = [*lift_fields(field), *([("option-warmups-0", False)] if field == "warmup" else [])]
    body = script.sent(lifts("Mine", cell), *chosen)
    [row] = body["rows"]
    check(body, row["sets"][0], row.get("notes", ""), field, value, cell.strip('"'))


@pytest.mark.parametrize("field, cell, value", RIDE_CELLS)
def test_each_detail_of_a_cardio_entry_is_read_from_the_column_picked_for_it(script, field, cell, value):
    body = script.sent(rides("Mine", cell), *ride_fields(field))
    [row] = body["rows"]
    check(body, row, row.get("notes", ""), field, value, cell)


def test_a_unit_in_the_columns_name_is_turned_and_the_rows_unit_column_is_not_taken_for_a_detail(script):
    body = script.sent("Date,Activity,Minutes,Distance,Unit,Gain (ft),Moving (h)\n2026-12-01,Outdoor Run,30,3,mi,1000,0.25\n"
                       "2026-12-01,Outdoor Run,30,3,mi,,\n", ("field-0-5", "climbed_m"), ("field-0-6", "moving_min"))
    assert held(body["rows"][0], ON_CARDIO) == {"climbed_m": 304.8, "moving_min": 15} and not held(body["rows"][1], ON_CARDIO)
    body = script.sent("Date,Activity,Minutes,Distance,Unit,Gain\n2026-12-01,Outdoor Run,30,3,mi,35\n", ("field-0-5", "climbed_m"))
    assert held(body["rows"][0], ON_CARDIO) == {"climbed_m": 35}


def test_a_whole_workouts_details_are_joined_from_its_rows_or_kept_in_the_note(script):
    body = script.sent(lifts("Began,Took,Felt,Kit", "18:40,1h 10m,7,belt", "18:30,1h 10m,8,Belt; wraps", ",,,"),
                       *lift_fields("start", "workout_min", "effort", "gear"))
    [row] = body["rows"]
    assert held(row, ON_A_WORKOUT) == {"start": "2026-12-01T18:30:00+05:30", "minutes": 70, "gear": ["Belt", "wraps"]}
    assert row["notes"] == "Felt, Back Squat: set 1 7, set 2 8"
    assert any("Felt: 2 rows keep it in the note" in x and "do not agree" in x for x in body["read_as"])


def test_a_start_of_its_own_gives_the_day_and_a_file_of_midnights_gives_no_start(script):
    text = "When,Exercise,Weight (kg),Reps\n2026-12-01 {},Back Squat,100,5\n"
    [row] = script.sent(text.format("18:30"), ("field-0-0", "start"))["rows"]
    assert (row["date"], row["start"]) == ("2026-12-01", "2026-12-01T18:30:00+05:30")
    [row] = script.sent(text.format("00:00"), ("field-0-0", "start"))["rows"]
    assert row["date"] == "2026-12-01" and "start" not in row


def test_every_detail_is_a_choice_of_its_kind_of_file_and_none_is_guessed(script):
    names = ("RPE", "Rest", "Side", "Gear", "Effort")
    answer = script.read(lifts(",".join(names), "8,90,left,belt,7"))
    assert [answer["controls"][f"field-0-{k}"] for k in range(4, 9)] == ["skip"] * 5
    for field in ("reps_left", "rpe", "warmup", "side", "rest_s", "technique", "setup", "start", "end", "workout_min", "effort", "gear"):
        script.read(lifts("Mine", "1"), *lift_fields(field))  # read() refuses a choice the list does not hold
    for field in ("start", "effort", "moving_min", "moving_s", "climbed_m", "gear", "route", "match", "result"):
        script.read(rides("Mine", "1"), *ride_fields(field))


# ---------------------------------------------------------------- a file with none of these columns

def test_a_file_with_none_of_these_columns_is_sent_as_before(script):
    body = script.sent("Date,Exercise,Weight (kg),Reps\n2026-12-01 18:00,Back Squat,100,5\n2026-12-01 18:05,Back Squat,100,5\n")
    assert body == {
        "rows": [{"kind": "lift_session", "date": "2026-12-01",
                  "sets": [{"exercise": "Back Squat", "weight": "100", "reps": "5", "times": 2}]}],
        "units": {"weight_unit": "kg"}, "source": None, "left_out": [],
        "mappings": [{"headers": ["Date", "Exercise", "Weight (kg)", "Reps"], "shape": "mapped", "kind": "lift",
                      "fields": ["date", "exercise", "weight", "reps"], "zone": "local", "units": {"weight_unit": "kg"},
                      "options": {}, "date_format": "iso", "names": {"lift": {}, "cardio": {}}}],
        "read_as": ["These sets name no workout, so the times of the sets tell them apart: the sets of one day are one "
                    "workout, and a gap of more than 3 hours starts another."],
        "row_lines": [[[2, 3]]], "line_sets": [],
        "shapes": [{"file_kind": "csv", "headers": ["Date", "Exercise", "Weight (kg)", "Reps"], "kind": "lift",
                    "fields": ["date", "exercise", "weight", "reps"], "date_format": "iso"}]}


@pytest.mark.parametrize("name", ["mfp_exercise.csv", "spotter"])
def test_the_files_of_the_other_apps_send_no_detail(script, name):
    path = FIXTURES / name
    data = path.read_bytes() if path.is_file() else None
    if data is None:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for f in sorted(path.glob("*.csv")):
                z.writestr(f.name, f.read_bytes())
        data, name = out.getvalue(), "export.zip"
    body = script.sent(data, name=name)
    assert not any(held(r, [n for n in ON_CARDIO]) for r in body["rows"])
    assert not any(held(x, ON_A_SET) for r in body["rows"] for x in r.get("sets", []))
    assert not any("minutes" in r for r in body["rows"] if r["kind"] == "lift_session")
    assert all("details" not in m["options"] for m in body["mappings"])
