"""The import page's reading rules (Stage 9, fix job R-P), in Chromium: each test is a case beside the review probes'
own (tests/browser/test_stage9_review_probes.py) for one rule the page keeps, so the same kind of fault cannot come
back in another shape. Rule 1: two readings that give other numbers are asked, never guessed. Rule 2: a unit belongs to
its column. Rule 3: what the page shows is what it sends. Rule 4: rows keep their grouping and fields. Rule 5: bounds
come before work. Rule 6: a file may be hostile. Rule 7: a first row is column names only if it looks like them. Rule
8: no dead ends. Rule 9: each pick starts afresh. Every input is made here from synthetic data, or exported from a
synthetic account. Nothing reaches the network."""

from datetime import date, timedelta

from app import services
from app.services import export

from .test_import_page import FIXTURES, names_shown, ok, pick, send, staged_rows, tags, zipped
from .test_stage9_probes import shown_problem, zip_of
from .test_stage9_review_probes import bodies, file_index, go, said, unit, windows_paths


def field(w, file: int, col: int) -> str:
    return w.page.input_value(f"#field-{file}-{col}")


def shown(w) -> str:
    return w.page.inner_text("#import-map")


def lift_sets(uid: int) -> list[dict]:
    return [x for r in staged_rows(uid) if r["kind"] == "lift_session" for x in r["sets"]]


# ---------------------------------------------------------------- rule 1: asked, never guessed

def test_two_digit_years_that_read_both_ways_with_a_total_row_are_asked(page, served):
    pick(page, "w.csv", b"date,weight_kg\n03/04/26,80\n05/06/26,81\nTotal,\n")
    assert page.page.input_value("#format-0") == ""
    assert "could be day first" in shown(page)


def test_a_time_of_day_beside_a_duration_is_left_out_and_the_duration_is_sent(page, served):
    pick(page, "runs.csv", b"Date,Activity,Time,Duration (min)\n2026-12-10,Outdoor Run,06:45,30\n"
                           b"2026-12-11,Outdoor Run,18:05,32\n")
    assert field(page, 0, 2) == "skip" and field(page, 0, 3) == "minutes"
    assert "time of day" in shown(page)
    go(page)
    assert sorted(float(r["minutes"]) for r in bodies(page)[-1]["rows"]) == [30.0, 32.0]


def test_a_two_digit_year_past_this_year_is_left_out_and_said(page, served):
    pick(page, "w.csv", b"date,weight_kg\n05/13/99,80\n05/14/26,81\n")
    assert page.page.input_value("#format-0") == "mdy2"
    assert "past this year" in shown(page)
    go(page)
    body = bodies(page)[-1]
    assert [r["date"][:10] for r in body["rows"]] == ["2026-05-14"]
    assert any("2-digit year" in x["reason"] for x in body["left_out"]), body["left_out"]


# ---------------------------------------------------------------- rule 2: a unit belongs to its column

def test_a_unit_in_brackets_after_words_is_the_columns_unit(page, served):
    pick(page, "w.csv", b"Date,Weight in the morning (kg)\n2026-12-10,80.5\n")
    assert field(page, 0, 1) == "weight" and page.page.input_value("#unit-weight_unit") == "kg"


def test_calories_in_kcal_beside_kilojoules_take_the_kcal_column_only(page, served):
    pick(page, "food.csv", b"Date,Meal,Food,Energy (kJ),Energy (kcal)\n2026-12-10,Lunch,Rice,1255,300\n")
    assert [field(page, 0, c) for c in (3, 4)] == ["skip", "kcal"]
    assert "kilojoules" in shown(page)
    go(page)
    assert [e["kcal"] for r in bodies(page)[-1]["rows"] for e in r["entries"]] == ["300"]


def test_a_body_size_in_inches_beside_one_in_cm_keeps_its_own_unit(page, served):
    pick(page, "sizes.csv", b"Date,Waist (cm),Hips in.\n2026-12-10,90,40\n")
    go(page)
    body = bodies(page)[-1]
    got = {r["measurement_kind"]: (r["value"], unit(body, r, "length_unit")) for r in body["rows"]}
    assert got == {"waist": ("90", "cm"), "hips": ("40", "in")}, got


def test_a_distance_and_a_speed_in_miles_are_sent_in_miles(page, served):
    pick(page, "rides.csv", b"Date,Activity,Minutes,Distance (mi),Speed (mph)\n2026-12-10,Outdoor Cycling,60,15,15\n")
    go(page)
    body = bodies(page)[-1]
    [row] = body["rows"]
    assert (row["distance"], row["speed"], unit(body, row, "distance_unit")) == ("15", "15", "mi"), body


# ---------------------------------------------------------------- rule 3: what is shown is what is sent

def test_a_spotter_session_id_left_out_leaves_its_sets_out_and_says_why(page, served):
    files = {x.name: x.read_bytes() for x in sorted((FIXTURES / "spotter").iterdir())}
    pick(page, "spotter-export.zip", zipped(files), "application/zip")
    k = file_index(page, "lift_sets.csv")
    labels = page.page.locator(f".map-file[data-file='{k}'] .map-columns th label").all_inner_texts()
    col = labels.index("session_id")
    assert field(page, k, col) == "session"
    page.page.select_option(f"#field-{k}-{col}", "skip")
    go(page)
    body = bodies(page)[-1]
    assert not [r for r in body["rows"] if r["kind"] == "lift_session"]
    assert any("session_id is left out" in x["reason"] for x in body["left_out"]), body["left_out"]


def test_weight_metadata_turned_off_sends_nothing_of_it(page, served, make_user):
    them = make_user(time_zone="UTC").id
    ok(services.log_bodyweight(them, {"lb": 176.4, "mode": "reading", "date": "2026-12-10"}, "web"))
    pick(page, "spotter-export.zip", zip_of(ok(export.export_data(them))["files"]), "application/zip")
    k = file_index(page, "weight_metadata.csv")
    assert "Used with bodyweight.csv" in page.page.inner_text(f".map-file[data-file='{k}']")
    page.page.uncheck(f"#logged-{k}")
    assert "Not used" in page.page.inner_text(f".map-file[data-file='{k}']")
    go(page)
    body = bodies(page)[-1]
    weighed = [(r["weight"], unit(body, r, "weight_unit")) for r in body["rows"] if r["kind"] == "bodyweight"]
    assert len(weighed) == 1 and weighed[0][0] != "176.4" and weighed[0][1] == "kg", weighed


# ---------------------------------------------------------------- rule 4: rows keep grouping and fields

def test_two_workouts_on_one_day_told_apart_by_workout_id_stay_two(page, served):
    pick(page, "log.csv", b"date,workout_id,exercise,weight_kg,reps,notes\n2026-01-02,7,Back Squat,80,5,AM\n"
                          b"2026-01-02,8,Bench Press,60,5,PM\n")
    send(page)
    sessions = [r for r in staged_rows(served.user_id) if r["kind"] == "lift_session"]
    assert sorted(s.get("notes") for s in sessions) == ["AM", "PM"]


def test_a_lift_files_run_in_miles_goes_as_cardio_with_its_distance_unit_and_notes(page, served):
    pick(page, "log.csv", b"Date,Exercise,Weight (kg),Reps,Distance (mi),Minutes,Notes\n"
                          b"2026-12-10,Back Squat,100,5,,,Heavy\n2026-12-10,Outdoor Run,,,3.1,25,Easy\n")
    go(page)
    body = bodies(page)[-1]
    [run] = [r for r in body["rows"] if r["kind"] == "cardio_entry"]
    assert (run["distance"], unit(body, run, "distance_unit"), float(run["minutes"]), run.get("notes")) == (
        "3.1", "mi", 25.0, "Easy"), run


def test_one_field_given_to_two_columns_is_refused_before_a_send(page, served):
    pick(page, "w.csv", b"date,day,weight_kg\n2026-12-10,2026-12-11,80\n")
    page.page.select_option("#field-0-1", "date")
    assert "Date is given to 2 columns" in shown(page)
    assert go(page) is None and "given to 2 columns" in said(page)
    assert bodies(page) == []


def test_an_unknown_hold_in_a_lift_file_is_a_held_lift_not_cardio(page, served):
    pick(page, "log.csv", b"date,exercise,weight_kg,reps,seconds\n2026-12-10,Back Squat,100,5,\n"
                          b"2026-12-10,Zorbo Wall Sit,,,50\n")
    k = next(i for i, (n, _) in enumerate(names_shown(page).items()) if n == "Zorbo Wall Sit")
    assert names_shown(page)["Zorbo Wall Sit"]["list"] == "lift"
    assert page.page.input_value(f"#name-{k}-records") == "time"
    send(page)
    assert {"exercise": "Zorbo Wall Sit", "weight": "0", "time_s": "50"} in lift_sets(served.user_id)
    assert not [r for r in staged_rows(served.user_id) if r["kind"] == "cardio_entry"]


# ---------------------------------------------------------------- rule 5: bounds before work

def test_a_row_of_5000_sets_is_left_out_and_the_rest_sent(page, served):
    pick(page, "log.csv", b"date,exercise,sets,reps,weight_kg\n2026-12-10,Back Squat,5000,5,100\n"
                          b"2026-12-10,Bench Press,3,5,60\n")
    go(page)
    body = bodies(page)[-1]
    assert [x["exercise"] for r in body["rows"] for x in r["sets"]] == ["Bench Press"]
    assert any("more than 1,000 sets" in x["reason"] for x in body["left_out"]), body["left_out"]


def test_more_names_than_the_bound_draw_no_name_and_say_how_to_split(page, served):
    lines = ["date,exercise,weight_kg,reps"] + [f"2026-12-10,Zorbo Quux Variant {k:03d},60,5" for k in range(400)]
    pick(page, "many.csv", ("\n".join(lines) + "\n").encode())
    assert page.page.locator("#import-names-step select").count() == 0
    assert "more than 300 exercises" in page.page.inner_text("#import-names-step")
    assert go(page) is None and "Split the file" in said(page)


# ---------------------------------------------------------------- rule 6: a hostile file

def test_names_that_are_object_words_are_names_like_any_other(page, served):
    pick(page, "log.csv", b"date,exercise,weight_kg,reps\n2026-12-10,constructor,60,5\n2026-12-10,toString,40,5\n"
                          b"2026-12-10,hasOwnProperty,20,5\n")
    assert {"constructor", "toString", "hasOwnProperty"} <= set(names_shown(page))
    go(page)
    names = bodies(page)[-1]["mappings"][0]["names"]["lift"]
    assert {"constructor", "toString", "hasOwnProperty"} <= set(names), names


def test_a_spotter_archive_with_windows_paths_joins_its_sets_to_their_session(page, served):
    files = {f"export|{n}": (FIXTURES / "spotter" / n).read_bytes() for n in ("lift_sessions.csv", "lift_sets.csv")}
    pick(page, "export.zip", windows_paths(files), "application/zip")
    assert tags(page) == ["Spotter: recognised"] * 2
    go(page)
    ids = [r.get("source", {}).get("id") for r in bodies(page)[-1]["rows"] if r["kind"] == "lift_session"]
    assert ids == ["lift_session:11"], ids


def test_a_manifest_that_cannot_be_read_is_named_as_the_reason(page, served):
    files = {"manifest.csv": b'format_version,file,rows\n2,bodyweight.csv,1\n"',
             "bodyweight.csv": (FIXTURES / "spotter" / "bodyweight.csv").read_bytes()}
    pick(page, "spotter-export.zip", zipped(files), "application/zip")
    assert page.page.is_hidden("#import-map") and "manifest.csv cannot be read" in shown_problem(page)
    assert page.posts == []


# ---------------------------------------------------------------- rule 7: a header only if it looks like one

def test_a_first_row_of_a_time_and_a_weight_with_its_unit_is_a_row(page, served):
    pick(page, "w.csv", b"2026-12-10T07:00,81.2 kg\n2026-12-11T07:00,81.0 kg\n")
    assert "no header row" in shown(page)
    page.page.select_option("#field-0-1", "weight")
    go(page)
    body = bodies(page)[-1]
    assert len(body["rows"]) == 2
    assert [m["headers"] for m in body["mappings"]] == [["Column 1: a date", "Column 2: a number"]]


def test_a_saved_headerless_mapping_is_offered_to_check_and_preview_waits_for_the_tick(page, served):
    pick(page, "a.csv", b"2026-12-10,80.5 kg\n")
    page.page.select_option("#field-0-1", "weight")
    send(page)
    page.page.goto(f"{page.base_url}/settings/import")
    pick(page, "b.csv", b"2026-12-12,81.5 kg\n")
    assert tags(page) == ["A saved mapping to check"] and field(page, 0, 1) == "weight"
    assert go(page) is None and "tick that they are right" in said(page)
    page.page.check("#confirm-0")
    assert go(page) is not None


def test_a_header_like_1rm_is_a_column_name(page, served):
    pick(page, "log.csv", b"Date,Exercise,Reps,1RM\n2026-12-10,Back Squat,5,140\n")
    assert "no header row" not in shown(page)
    assert "1RM" in page.page.locator(".map-columns th label").all_inner_texts()


# ---------------------------------------------------------------- rule 8: no dead ends

def test_reps_with_no_weight_column_ask_no_unit_and_are_sent_at_0(page, served):
    pick(page, "dips.csv", b"Date,Exercise,Reps,Notes\n2026-12-10,Dip,12,easy\n")
    assert page.page.locator("[id^='unit-']").count() == 0
    send(page)
    assert lift_sets(served.user_id) == [{"exercise": "Dip", "weight": "0", "reps": "12"}]


# ---------------------------------------------------------------- rule 9: each pick starts afresh

def test_a_new_pick_takes_away_the_ranges_and_the_files_of_the_last(page, served):
    first = date(2026, 12, 16) - timedelta(days=2000)
    lines = ["date,weight_kg"] + [f"{first + timedelta(days=k)},80" for k in range(2001)]
    pick(page, "weights.csv", ("\n".join(lines) + "\n").encode())
    page.page.click("#import-go")
    page.page.wait_for_selector("#import-ranges button", timeout=60_000)
    pick(page, "small.csv", b"date,weight_kg\n2026-12-10,80.5\n")
    assert page.page.locator("#import-ranges button").count() == 0
    assert [h.split(" ")[0] for h in page.page.locator(".map-file h3").all_inner_texts()] == ["small.csv"]


def test_focus_stays_on_a_unit_changed_by_keyboard(page, served):
    pick(page, "w.csv", b"date,weight\n2026-12-10,80.5\n")
    p = page.page
    p.focus("#unit-weight_unit")
    p.keyboard.press("ArrowDown")
    p.wait_for_timeout(300)
    assert p.input_value("#unit-weight_unit") != ""
    assert p.evaluate("document.activeElement && document.activeElement.id") == "unit-weight_unit"


def test_pasted_rows_after_a_pick_replace_the_files_sections(page, served):
    pick(page, "w.csv", b"date,weight_kg\n2026-12-10,80.5\n")
    page.page.fill("#pasted", "date\tweight_kg\n2026-12-13\t80.1\n")
    page.page.click("#import-paste button[value=paste]")
    page.page.wait_for_selector("#import-map:not([hidden])")
    assert [h.split(" ")[0] for h in page.page.locator(".map-file h3").all_inner_texts()] == ["Pasted"]
