"""The import page in Chromium: each recognised shape read on the device from a synthetic fixture, a repeated header,
JSON, a zip, pasted rows, a unit the person changes, unsafe zips refused, and no request that carries the file or a
column the person left out. What the server staged is read back from the test database."""

import io
import json
import struct
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import select

from app import db, fitness_store, import_store, rules, services
from app.models import Exercise
from app.services import common, export, import_file

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "imports"
SPOTTER = FIXTURES / "spotter"


def staged_rows(user_id: int) -> list[dict]:
    with db.new_session() as s:
        return [json.loads(p) for p in s.scalars(select(import_store.Stage.payload).where(
            import_store.Stage.user_id == user_id).order_by(import_store.Stage.batch_id, import_store.Stage.position))]


def zipped(files: dict[str, bytes], method=zipfile.ZIP_DEFLATED) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=method) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


def pick(watched, name: str, data: bytes, mime="text/csv"):
    page = watched.page
    page.set_input_files("#import-pick", files=[{"name": name, "mimeType": mime, "buffer": data}])
    page.wait_for_selector("#import-map:not([hidden]), #import-problem:not([hidden])")


def pick_file(watched, path: Path):
    pick(watched, path.name, path.read_bytes())


def send(watched):
    page = watched.page
    with page.expect_navigation():
        page.click("#import-go")
    assert "batch=" in page.url, page.content()[-2000:]
    return int(page.url.split("batch=")[1].split("&")[0])


def tags(watched) -> list[str]:
    return [t.strip() for t in watched.page.locator(".map-file h3 .tag").all_inner_texts()]


def no_file_in_any_post(watched, *texts: str):
    """No POST body holds any of these texts (a file's own bytes, a column left out)."""
    assert watched.posts, "nothing was sent"
    for body in watched.posts:
        for text in texts:
            assert text.encode() not in body, text


# ---------------------------------------------------------------- each shape

def test_hevy_workouts_header_kg_values_lb_the_person_picks_lb_and_cardio_sets_stay(page, served):
    pick_file(page, FIXTURES / "hevy_workouts.csv")
    assert tags(page) == ["Hevy: recognised"]
    assert page.page.input_value("#unit-weight_unit") == "kg"  # the header's unit fills the choice
    page.page.select_option("#unit-weight_unit", "lb")
    page.page.get_by_label("Squat (Machine)", exact=True).select_option("Leg Press")
    assert page.page.get_by_label("Pull Up", exact=True).input_value() == "Pull-Up"  # log's pick for the word
    page.page.get_by_label("Cycling", exact=True).select_option("Stationary Bike")
    batch = send(page)
    rows = staged_rows(served.user_id)
    sessions = [r for r in rows if r["kind"] == "lift_session"]
    cardio = [r for r in rows if r["kind"] == "cardio_entry"]
    assert [s["date"] for s in sessions] == ["2026-12-12", "2026-12-10"]
    assert sessions[0]["sets"] == [{"exercise": "Leg Press", "weight": "210", "reps": "8", "times": 2}]  # no warm-up
    assert {"exercise": "Pull-Up", "weight": "0", "reps": "10"} in sessions[1]["sets"]
    assert sorted((c["date"], c["exercise"], c["minutes"], c["distance"]) for c in cardio) == [
        ("2026-12-08", "Stationary Bike", 30, "10.2"), ("2026-12-12", "Stationary Bike", 15, "3.5")]
    view = import_file.view(served.user_id, batch)
    assert "weights in lb" in view["units"] and "Warm-up sets: 1" in " ".join(
        g for x in view["groups"] for g in x["examples"])
    no_file_in_any_post(page, "19:40", "\"weight\":\"95\"")  # end_time left out; the warm-up set left out


def test_hevy_measurements_give_weigh_ins_and_a_waist(page, served):
    pick_file(page, FIXTURES / "hevy_measurements.csv")
    assert tags(page) == ["Hevy: recognised"]
    send(page)
    rows = staged_rows(served.user_id)
    assert sorted((r["kind"], r["date"]) for r in rows) == [
        ("bodyweight", "2026-12-07"), ("bodyweight", "2026-12-14"), ("measurement", "2026-12-14")]


def test_myfitnesspal_zip_asks_the_weight_unit_and_leaves_calorie_adjustments_out(page, served):
    pick(page, "File-Export.zip", zipped({f"{n}.csv": (FIXTURES / f"mfp_{n}.csv").read_bytes()
                                         for n in ("nutrition", "exercise", "measurement")}), "application/zip")
    assert tags(page) == ["MyFitnessPal: recognised"] * 3
    assert "names no unit" in page.page.inner_text("#import-map")
    page.page.get_by_label("Running (jogging)", exact=True).select_option("Outdoor Run")
    page.page.click("#import-go")
    assert "unit" in page.page.inner_text("#import-map-problem")  # asked, never assumed
    page.page.select_option("#unit-weight_unit", "kg")
    batch = send(page)
    rows = staged_rows(served.user_id)
    foods = [r for r in rows if r["kind"] == "food_entry"]
    assert [len(f["entries"]) for f in foods] == [3, 1]
    assert foods[0]["entries"][2] == {"description": "MyFitnessPal snack total", "kcal": "180.2", "meal": "snack",
                                      "protein_g": "4", "carbs_g": "25", "fat_g": "6"}
    assert [r["exercise"] for r in rows if r["kind"] == "cardio_entry"] == ["Outdoor Run"]
    assert len([r for r in rows if r["kind"] == "bodyweight"]) == 2
    left = import_file.view(served.user_id, batch)["groups"][4]
    assert left["key"] == "left_out" and "The app's calorie adjustment, not exercise: 2" in left["examples"]


def test_cronometer_leaves_out_total_and_servings_and_asks_where_uncategorized_goes(page, served):
    pick(page, "cronometer.zip", zipped({n.replace("cronometer_", ""): (FIXTURES / n).read_bytes() for n in (
        "cronometer_dailysummary.csv", "cronometer_servings.csv", "cronometer_biometrics.csv",
        "cronometer_exercises.csv")}), "application/zip")
    assert tags(page) == ["Cronometer: recognised"] * 4
    assert "daily summary" in page.page.inner_text("#import-map")  # the servings file, left out with its reason
    page.page.click("#import-go")
    assert "Uncategorized" in page.page.inner_text("#import-map-problem")  # asked, never refused
    page.page.get_by_label("Uncategorized", exact=True).select_option("snack")
    send(page)
    rows = staged_rows(served.user_id)
    foods = {r["date"]: r["entries"] for r in rows if r["kind"] == "food_entry"}
    assert foods == {"2026-12-14": [{"description": "Cronometer breakfast total", "kcal": "350.0", "meal": "breakfast",
                                     "protein_g": "18.0", "carbs_g": "40.0", "fat_g": "12.0"},
                                    {"description": "Cronometer snack total", "kcal": "210.0", "meal": "snack",
                                     "protein_g": "4.0", "carbs_g": "30.0", "fat_g": "8.0"}],
                     "2026-12-15": [{"description": "Cronometer dinner total", "kcal": "690.0", "meal": "dinner",
                                     "protein_g": "40.0", "carbs_g": "60.0", "fat_g": "25.0"}]}
    assert [r["weight"] for r in rows if r["kind"] == "bodyweight"] == ["79.8", "79.6"]
    no_file_in_any_post(page, "Oat porridge", "560.0")


def test_the_spotter_export_zip_of_13_files_comes_back_with_its_ids(page, served):
    files = {p.name: p.read_bytes() for p in sorted(SPOTTER.iterdir())}
    assert len([n for n in files if n.endswith(".csv")]) == 13
    pick(page, "spotter-export.zip", zipped(files), "application/zip")
    assert set(tags(page)) == {"Spotter: recognised"} and len(tags(page)) == 13
    send(page)
    rows = staged_rows(served.user_id)
    assert sorted(r["kind"] for r in rows) == ["bodyweight", "bodyweight", "cardio_entry", "food_entry",
                                               "lift_session", "measurement"]
    session = next(r for r in rows if r["kind"] == "lift_session")
    assert session == {"kind": "lift_session", "date": "2026-12-11", "notes": "Heavy day",
                       "source": {"id": "lift_session:11"},
                       "sets": [{"exercise": "Back Squat", "weight": "100", "reps": "5"},
                                {"exercise": "Back Squat", "weight": "102.5", "reps": "5"}]}
    assert {r["source"]["id"] for r in rows if r["kind"] == "bodyweight"} == {"bodyweight:21", "bodyweight:22"}
    no_file_in_any_post(page, "person@example.com", "Roti")


def test_strava_with_its_repeated_header_takes_the_first_columns_and_says_check_the_columns(page, served):
    pick_file(page, FIXTURES / "strava_activities.csv")
    assert tags(page) == ["Strava: recognised, check the columns"]
    labels = page.page.locator(".map-columns th label").all_inner_texts()
    assert "Distance" in labels and "Distance (2)" in labels and "Elapsed Time (2)" in labels
    page.page.click("#import-go")
    assert "distances" in page.page.inner_text("#import-map-problem")  # the header names no unit: asked
    page.page.select_option("#unit-distance_unit", "km")
    send(page)
    rows = staged_rows(served.user_id)
    assert [(r["date"], r["exercise"], r["minutes"], r["distance"], r["avg_hr"], r["source"]) for r in rows] == [
        ("2026-12-14T06:12:45Z", "Outdoor Run", 30.5, "5.02", "152.0", {"id": "9000000001"}),
        ("2026-12-15T17:40:00Z", "Outdoor Cycling", 60, "20.4", "140.0", {"id": "9000000002"})]
    no_file_in_any_post(page, "Private note text", "Morning Run", "5020.0")


# ---------------------------------------------------------------- JSON, paste and a saved mapping

def test_a_json_object_holding_one_list_is_mapped_and_its_unmapped_note_never_sent(page, served):
    pick_file(page, FIXTURES / "weights.json")
    assert tags(page) == ["Not recognised: say what each column is"]
    assert page.page.input_value("#unit-weight_unit") == "lb"
    batch = send(page)
    assert [(r["date"], r["weight"]) for r in staged_rows(served.user_id)] == [("2026-12-13", "176.4"),
                                                                             ("2026-12-14", "175.9")]
    no_file_in_any_post(page, "unmapped private note", "exported")
    with db.new_session() as s:
        saved = s.scalars(select(import_store.Mapping.mapping)).all()
    assert len(saved) == 1 and "176.4" not in saved[0] and "private" not in saved[0]
    assert import_file.view(served.user_id, batch)["status"] == "staged"


def test_pasted_tab_separated_rows_are_read_on_the_device_too(page, served):
    page.page.fill("#pasted", "date\tweight_kg\tcomment\n2026-12-13\t80.1\tpasted secret\n2026-12-14\t80.0\tx\n")
    page.page.click("#import-paste button[value=paste]")
    page.page.wait_for_selector("#import-map:not([hidden])")
    send(page)
    assert [r["weight"] for r in staged_rows(served.user_id)] == ["80.1", "80.0"]
    no_file_in_any_post(page, "pasted secret")


def test_a_saved_mapping_is_used_for_the_same_headers_next_time(page, served):
    pick_file(page, FIXTURES / "weights.json")
    page.page.select_option("#unit-weight_unit", "kg")
    send(page)
    page.page.goto(f"{served.base_url}/settings/import")
    pick_file(page, FIXTURES / "weights.json")
    assert tags(page) == ["Your saved mapping"] and page.page.input_value("#unit-weight_unit") == "kg"


# ---------------------------------------------------------------- unsafe zips

def flagged(data: bytes) -> bytes:
    """A zip whose every entry says it is encrypted (bit 0 of the general purpose flags)."""
    out = bytearray(data)
    for sig, at in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        start = 0
        while (k := out.find(sig, start)) >= 0:
            out[k + at] |= 1
            start = k + 4
    return bytes(out)


def lying(data: bytes) -> bytes:
    """A zip whose central directory says its one entry opens to 10 bytes."""
    out = bytearray(data)
    k = out.find(b"PK\x01\x02")
    out[k + 24:k + 28] = struct.pack("<I", 10)
    return bytes(out)


CSV = (FIXTURES / "mfp_measurement.csv").read_bytes()


@pytest.mark.parametrize("name, data, said", [
    ("locked.zip", flagged(zipped({"a.csv": CSV})), "locked with a password"),
    ("nested.zip", zipped({"inner.zip": zipped({"a.csv": CSV})}), "holds another zip"),
    ("many.zip", zipped({f"f{k}.csv": CSV for k in range(41)}), "holds 41 files"),
    ("huge.zip", zipped({"a.csv": b"0" * (51 * 1024 * 1024)}), "opens to more than 50.0 MB"),
    ("lying.zip", lying(zipped({"a.csv": CSV * 50})), "opens to more than it says"),
])
def test_an_unsafe_zip_is_refused_on_the_device_and_nothing_is_sent(page, name, data, said):
    pick(page, name, data, "application/zip")
    assert said in page.page.inner_text("#import-problem") and page.page.is_hidden("#import-map")
    assert page.posts == []


# ---------------------------------------------------------------- size: the 412-workout files

@pytest.mark.parametrize("name, sets", [("hevy_412_compact.csv", 412), ("hevy_412_wide.csv", 3708)])
def test_412_workouts_go_in_one_post_under_1_mib(page, served, name, sets):
    pick_file(page, FIXTURES / name)
    send(page)
    rows = staged_rows(served.user_id)
    assert len(rows) == 412 and sum(x.get("times", 1) for r in rows for x in r["sets"]) == sets
    body = page.posts[-1]
    print(f"{name}: file {(FIXTURES / name).stat().st_size} bytes, post {len(body)} bytes")
    assert len(body) < 1024 * 1024


def test_the_yes_on_the_preview_publishes_and_a_reload_shows_the_status(page, served):
    pick_file(page, FIXTURES / "hevy_measurements.csv")
    batch = send(page)
    assert "Check before you import" in page.page.inner_text("main")
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    assert "Imported" in page.page.inner_text("main")
    page.page.reload()
    assert "Imported" in page.page.inner_text("main") and len(page.posts) == 2
    assert import_file.view(served.user_id, batch)["status"] == "published"


# ---------------------------------------------------------------- exercise names, before anything is sent

def ok(out: dict) -> dict:
    assert "error" not in out, out
    return out


def names_shown(watched) -> dict[str, dict]:
    """Each name the names step lists: {name: {list, rows, says, chosen, offered}}. chosen is the name's own select
    (the controls under a name kept as the person's own are not it); offered, every value that select holds."""
    out = {}
    for row in watched.page.locator("#import-names-step tbody tr:not([data-alias])").all():
        out[row.get_attribute("data-name")] = {
            "list": row.get_attribute("data-list"), "rows": row.locator(".count").inner_text(),
            "says": row.locator("td.remark").inner_text(),
            "chosen": row.locator("select[aria-describedby^='name-note']").input_value(),
            "offered": row.locator("select[aria-describedby^='name-note'] option").evaluate_all(
                "options => options.map(o => o.value)")}
    return out


def spotter_reads(name: str, kind: str) -> tuple[str, str, list[str]]:
    """(how, suggestion, choices) as Spotter's own Python reads a name with no history: log's matcher for a lift
    (rules.find_exercise with logging, then rules._pick for a plain word), cardio's for cardio, then the closest."""
    with db.new_session() as s:
        names = [e.name for e in common.exercises(s, kind)]
    if name in names:
        return "exact", name, []
    hit, word, candidates = rules.find_exercise(name, names, logging=kind == "lift")
    if hit:
        return "read", hit, []
    if word and kind == "lift":
        pick = rules._pick(word, candidates, {}, import_file.AS_LOGGED)[0]
        return ("picked", pick, list(candidates)) if pick else ("ask", "", list(candidates))
    if word:
        return "ask", "", list(candidates)
    close = rules._closest(name, names)
    return ("closest", close[0], close) if close else ("none", "", [])


OWN = "+"  # import.js' value for "Keep as my own exercise"


LIFT_NAMES = ["Squat (Machine)", "Bulgarian Split Squat (Dumbbell)", "Pull Up (Weighted)", "Lateral Raise (Dumbbell)",
              "Bench Press (Barbell)", "bench", "squat", "Farmers Carries", "Romanian Deadlift (Barbell)",
              "Hip Thrust (Machine)", "Leg Extension (Machine)", "Seated Cable Row - V Grip (Cable)",
              "Chest Fly (Machine)", "Moon Press", "Tricep Pushdown", "Bicep Curl (Dumbbell)", "Lat Pulldown (Cable)",
              "Face Pull", "Back Squat", "Shoulder Press (Plate Loaded)", "Cafe Squat", "Zzzq"]
CARDIO_NAMES = ["Cycling", "Running (jogging)", "Rowing Machine", "Walking", "Elliptical Trainer", "Outdoor Run"]


def test_each_name_reads_on_the_page_as_spotters_own_python_reads_it(page, served):
    """The page's matcher (import.js) against rules on the same names: what it fills in, and the closest names."""
    lines = ["date,exercise,weight,reps,minutes"]
    lines += [f"2026-12-1{k % 5},{n},{40 + k},5," for k, n in enumerate(LIFT_NAMES)]
    lines += [f"2026-12-1{k % 5},{n},,,{20 + k}" for k, n in enumerate(CARDIO_NAMES)]
    pick(page, "names.csv", ("\n".join(lines) + "\n").encode())
    shown = names_shown(page)
    for name, kind in [(n, "lift") for n in LIFT_NAMES] + [(n, "cardio") for n in CARDIO_NAMES]:
        how, suggestion, choices = spotter_reads(name, kind)
        if how == "exact":
            assert name not in shown, name  # held as written: not asked
            continue
        row = shown[name]
        if how in ("closest", "none"):  # not on the list: kept as the person's own by default (Stage 9, PX-B)
            assert (row["list"], row["chosen"]) == (kind, OWN), name
            assert all(c in row["offered"] for c in choices), name  # the closest is offered, never chosen first
        else:
            assert (row["list"], row["chosen"]) == (kind, suggestion), name
        if how == "closest":
            assert f"Closest: {', '.join(choices)}." in row["says"], (name, row["says"])
        elif how in ("ask", "picked"):
            assert all(c in row["says"] for c in choices if c != suggestion), (name, row["says"])
        elif how == "read":
            assert f"reads this as {suggestion}" in row["says"], name
    assert shown["Squat (Machine)"]["rows"] == "1 row"
    # Every name here is held, read, picked as log picks, or kept as the person's own: none is left to choose (a
    # word log would ask about is, and the loop above holds it blank). Nothing is sent before the person sends it.
    assert [n for n, r in shown.items() if r["chosen"] == ""] == []
    assert shown["Zzzq"]["chosen"] == OWN and shown["Running (jogging)"]["chosen"] == OWN
    assert page.posts == []


def test_a_name_left_out_takes_its_rows_out_and_says_so_and_nothing_else_is_guessed(page, served):
    pick_file(page, FIXTURES / "hevy_workouts.csv")
    shown = names_shown(page)
    assert shown["Squat (Machine)"]["rows"] == "2 rows" and "Closest: Hack Squat" in shown["Squat (Machine)"]["says"]
    assert shown["Bench Press (Barbell)"]["chosen"] == "Bench Press" and shown["Cycling"]["list"] == "cardio"
    page.page.get_by_label("Squat (Machine)", exact=True).select_option("-")
    page.page.select_option("#unit-weight_unit", "lb")
    batch = send(page)
    rows = staged_rows(served.user_id)
    assert not [x for r in rows if r["kind"] == "lift_session" for x in r["sets"] if "Squat" in x["exercise"]]
    left = {g["key"]: g for g in import_file.view(served.user_id, batch)["groups"]}["left_out"]
    assert "Rows of an exercise you left out: 2" in left["examples"]  # the warm-up set was left out first
    no_file_in_any_post(page, "Hack Squat")


def test_the_names_chosen_are_saved_with_the_mapping_and_offered_again_to_confirm(page, served):
    pick_file(page, FIXTURES / "hevy_workouts.csv")
    page.page.get_by_label("Squat (Machine)", exact=True).select_option("Leg Press")
    page.page.get_by_label("Cycling", exact=True).select_option("Stationary Bike")
    page.page.select_option("#unit-weight_unit", "lb")
    send(page)
    page.page.goto(f"{served.base_url}/settings/import")
    pick_file(page, FIXTURES / "hevy_workouts.csv")
    shown = names_shown(page)
    assert shown["Squat (Machine)"]["chosen"] == "Leg Press" and shown["Cycling"]["chosen"] == "Stationary Bike"
    assert shown["Squat (Machine)"]["says"].startswith("Your choice when you last sent this file.")
    with db.new_session() as s:
        saved = json.loads(s.scalars(select(import_store.Mapping.mapping)).one())
    assert saved["names"]["lift"]["Squat (Machine)"] == "Leg Press" and "210" not in json.dumps(saved)


# ---------------------------------------------------------------- a flagged lift, and the file picked again

def test_a_flagged_lift_sends_the_person_back_with_everything_filled_in_but_the_unit(page, served):
    """Header says kg, values are pounds. The person sends it as kg; the preview flags the lifts against their own;
    they pick the file again, and the mapping they sent, names included, is filled in: the unit is the one change."""
    ok(services.log_lifts(served.user_id, {"date": "2026-12-01", "sets": [
        {"exercise": "Bench Press", "exact": True, "weight_kg": 60, "reps": 5}]}, "web"))
    pick_file(page, FIXTURES / "hevy_workouts.csv")
    assert page.page.input_value("#unit-weight_unit") == "kg"
    page.page.get_by_label("Squat (Machine)", exact=True).select_option("Leg Press")
    page.page.get_by_label("Cycling", exact=True).select_option("Stationary Bike")
    first = send(page)
    flagged = page.page.locator("table.import-lifts tr.flagged th").all_inner_texts()
    assert any("Bench Press" in f for f in flagged), flagged
    with page.page.expect_navigation():
        page.page.get_by_role("link", name="pick the file again").click()
    pick_file(page, FIXTURES / "hevy_workouts.csv")
    before = {n: r["chosen"] for n, r in names_shown(page).items()}
    assert before["Squat (Machine)"] == "Leg Press" and before["Cycling"] == "Stationary Bike"
    assert page.page.input_value("#unit-weight_unit") == "kg" and tags(page) == ["Hevy: recognised"]
    page.page.select_option("#unit-weight_unit", "lb")  # the one change
    assert {n: r["chosen"] for n, r in names_shown(page).items()} == before
    second = send(page)
    assert second != first
    view = import_file.view(served.user_id, second)
    assert "weights in lb" in view["units"] and not [x for x in view["lifts"] if x["flag"]]
    bench = next(x for x in view["lifts"] if x["name"] == "Bench Press")
    assert bench["file"] == "62.37 kg" and bench["spotter"] == "60 kg"


# ---------------------------------------------------------------- the round trip

def test_a_spotter_export_read_back_brings_every_set_back_holds_and_carries_included(page, served, make_user):
    """A synthetic account with sets of reps, a bodyweight set, a hold's time and a carry's distance and time is
    exported (every file the export writes, the added ones of a switched store included); the files are read back through the page into a
    fresh account, published, and every set compares equal."""
    them = make_user(time_zone="UTC").id
    for day, sets, notes in [
        ("2026-12-10", [{"exercise": "Back Squat", "weight_kg": 100, "reps": 5},
                        {"exercise": "Back Squat", "weight_kg": 102.5, "reps": 5},
                        {"exercise": "Pull-Up", "weight_kg": 0, "reps": 10}], "Heavy day"),
        ("2026-12-12", [{"exercise": "Plank", "weight_kg": 0, "time_s": 60},
                        {"exercise": "Plank", "weight_kg": 10, "time_s": 45},
                        {"exercise": "Farmer's Carry", "weight_kg": 24, "distance_m": 40, "time_s": 30},
                        {"exercise": "Sled Push", "weight_kg": 80, "distance_m": 25.5}], None)]:
        ok(services.log_lifts(them, {"date": day, "new_session": True, **({"notes": notes} if notes else {}),
                                     "sets": [{**x, "exact": True} for x in sets]}, "web"))
    files = ok(export.export_data(them))["files"]
    assert {"lift_session_metadata.csv", "fitness_revisions.csv"} <= set(files)  # a switched export's added files
    pick(page, "spotter-export.zip", zipped({n: v.encode("utf-8") if isinstance(v, str) else v
                                             for n, v in files.items()}), "application/zip")
    assert set(tags(page)) == {"Spotter: recognised"}  # every file, README aside, is Spotter's: none is guessed
    assert page.page.locator("#import-names-step").count() == 0  # every name is Spotter's own
    send(page)
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    assert "Imported" in page.page.inner_text("main")
    assert every_set(served.user_id) == every_set(them) and len(every_set(them)) == 7


def every_set(uid) -> list[tuple]:
    Session, Set = fitness_store.ActivitySession, fitness_store.ActivitySet
    with db.new_session() as s:
        return [tuple(r) for r in s.execute(
            select(Session.date, Session.notes, Exercise.name, Set.set_number, Set.weight_kg, Set.reps, Set.time_s,
                   Set.distance_m).join(Session, Set.session_id == Session.id)
            .join(Exercise, Exercise.id == Set.exercise_id)
            .where(Session.user_id == uid, Session.deleted_at.is_(None)).order_by(Session.date, Set.id))]

