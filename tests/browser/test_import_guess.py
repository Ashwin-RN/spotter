"""The import page's first guess for a file no shape knows, in Chromium: one test a rule, each on a small synthetic file
made here, then the files another AI made up for the rehearsal (private/stage-9/samples/grok), each read cold and
what it writes recorded (lines starting RECORD, shown with -rP). That last test is skipped where the folder is absent:
its files are read from there, never copied in."""

from pathlib import Path

import pytest

from app.services import import_file

from app import rules

from .test_import_own import rows_field
from .test_import_page import every_set, pick, send, staged_rows, tags

SAMPLES = Path(__file__).resolve().parent.parent.parent / "private" / "stage-9" / "samples" / "grok"
LB = 0.45359237


def field(page, file: int, col: int) -> str:
    return page.page.input_value(f"#field-{file}-{col}")


def warnings(page) -> str:
    return "\n".join(page.page.locator(".map-file .warn-line").all_inner_texts())


def problem_after_go(page) -> str:
    page.page.click("#import-go")
    return page.page.inner_text("#import-map-problem")


def sent(page) -> dict:
    return rows_field(page.posts[-1])


# ---------------------------------------------------------------- a unit in a column's name

def test_a_unit_in_a_column_name_is_read_with_that_unit(page, served):
    """Duration(s) is seconds, never minutes; Weight(kg) fills kg; Distance(m) is metres. A hold of 90 seconds is sent
    as 90 seconds, and a squat's weight in kg."""
    pick(page, "sets.csv", b"Date,Exercise,Reps,Weight(kg),Duration(s),Distance(m)\n"
                           b"2026-12-10,Plank,,0,90,\n2026-12-10,Back Squat,5,100,,\n")
    assert [field(page, 0, c) for c in range(6)] == ["date", "exercise", "reps", "weight", "seconds", "distance_m"]
    assert page.page.input_value("#unit-weight_unit") == "kg"
    send(page)
    sets = [x for r in staged_rows(served.user_id) if r["kind"] == "lift_session" for x in r["sets"]]
    assert {"exercise": "Plank", "weight": "0", "time_s": "90"} in sets
    assert {"exercise": "Back Squat", "weight": "100", "reps": "5"} in sets


def test_a_cardio_distance_in_metres_is_sent_in_km_and_a_time_in_seconds_as_minutes(page, served):
    pick(page, "runs.csv", b"Date,Activity,Distance (m),Duration (s)\n2026-12-10,Outdoor Run,5000,1800\n")
    assert page.page.input_value("#kind-0") == "cardio"
    assert page.page.input_value("#unit-distance_unit") == "m"
    send(page)
    body = sent(page)
    assert body["units"]["distance_unit"] == "km"
    [run] = [r for r in staged_rows(served.user_id) if r["kind"] == "cardio_entry"]
    assert (float(run["distance"]), float(run["minutes"])) == (5.0, 30.0)


def test_a_time_column_whose_unit_cannot_be_told_is_asked_about_and_never_guessed(page, served):
    pick(page, "runs.csv", b"Date,Activity,Distance,Time\n2026-12-10,Outdoor Run,5,30\n")
    assert page.page.input_value("#kind-0") == "cardio" and field(page, 0, 3) == "skip"
    assert "cannot tell whether its numbers are seconds or minutes" in warnings(page)
    page.page.select_option("#field-0-3", "minutes")
    assert "cannot tell" not in warnings(page)
    page.page.select_option("#unit-distance_unit", "km")
    send(page)
    assert [float(r["minutes"]) for r in staged_rows(served.user_id)] == [30.0]


def test_a_time_written_as_a_clock_is_read_from_its_values(page, served):
    pick(page, "runs.csv", b"Date,Activity,Distance (km),Time\n2026-12-10,Outdoor Run,5,0:28:15\n")
    assert field(page, 0, 3) == "clock"
    send(page)
    assert [float(r["minutes"]) for r in staged_rows(served.user_id)] == [28.25]


# ---------------------------------------------------------------- the kind, from every column

def test_an_activity_with_a_distance_and_a_time_is_cardio_even_with_a_calories_column(page, served):
    pick(page, "acts.csv", b"Activity Type,Date,Distance (km),Calories,Time\nOutdoor Run,2026-12-10,5,410,0:30:00\n")
    assert page.page.input_value("#kind-0") == "cardio"
    assert [field(page, 0, c) for c in range(5)] == ["exercise", "date", "distance", "skip", "clock"]


def test_a_file_with_no_column_spotter_keeps_is_not_imported_and_says_why(page, served):
    pick(page, "people.csv", b"Athlete ID,First Name,Date Followed\n7,Ada,2026-11-02\n")
    assert page.page.input_value("#kind-0") == "none"
    assert "Not imported: no column of people.csv reads as a Spotter field" in warnings(page)


# ---------------------------------------------------------------- short and common names

def test_short_names_ex_wt_and_sets_are_guessed_and_a_sets_column_repeats_the_set(page, served):
    pick(page, "log.csv", b"date,ex,sets,reps,wt\n2026-12-10,Back Squat,3,5,100kg\n")
    assert page.page.input_value("#kind-0") == "lift"
    assert [field(page, 0, c) for c in range(5)] == ["date", "exercise", "sets", "reps", "weight"]
    send(page)
    [session] = staged_rows(served.user_id)
    assert session["sets"] == [{"exercise": "Back Squat", "weight": "100", "reps": "5", "times": 3}]
    assert sent(page)["units"]["weight_unit"] == "kg"


def test_a_type_column_of_meal_names_is_the_meal_and_name_is_the_food(page, served):
    pick(page, "food.csv", b"Date,Name,Type,Quantity,Calories,Fat (g)\n2026-12-10,Rice,Lunch,1,300,2\n"
                           b"2026-12-10,Apple,Snacks,1,95,0\n")
    assert page.page.input_value("#kind-0") == "food"
    assert [field(page, 0, c) for c in range(6)] == ["date", "description", "meal", "portion", "kcal", "fat_g"]
    send(page)
    [day] = staged_rows(served.user_id)
    assert day["entries"] == [{"description": "Rice", "kcal": "300", "meal": "lunch", "portion": "1", "fat_g": "2"},
                              {"description": "Apple", "kcal": "95", "meal": "snack", "portion": "1", "fat_g": "0"}]


# ---------------------------------------------------------------- dates

def test_day_first_two_digit_years_are_told_from_the_values_and_preselected(page, served):
    pick(page, "w.csv", b"date,weight_kg\n2/12/26,80.0\n13/11/26,80.1\n")
    assert page.page.input_value("#format-0") == "dmy2"
    send(page)
    assert sorted(r["date"] for r in staged_rows(served.user_id)) == ["2026-11-13", "2026-12-02"]


def test_month_first_is_told_from_a_second_number_past_12(page, served):
    pick(page, "w.csv", b"date,weight_kg\n12/02/2026,80.0\n11/13/2026,80.1\n")
    assert page.page.input_value("#format-0") == "mdy"


def test_dates_that_read_both_ways_are_asked_and_nothing_is_sent(page, served):
    pick(page, "w.csv", b"date,weight_kg\n02/03/2026,80.0\n04/05/2026,80.1\n")
    assert page.page.input_value("#format-0") == ""
    assert "could be day first" in warnings(page)
    assert "Choose how the dates of w.csv are written first." in problem_after_go(page)
    assert page.posts == []
    page.page.select_option("#format-0", "dmy")
    send(page)
    assert sorted(r["date"] for r in staged_rows(served.user_id)) == ["2026-03-02", "2026-05-04"]


# ---------------------------------------------------------------- a unit beside the number

def test_a_unit_beside_the_number_is_read_and_a_mix_is_flagged_before_the_yes(page, served):
    pick(page, "log.csv", b"date,exercise,reps,weight\n2026-12-10,Back Squat,5,60kg\n2026-12-10,Back Squat,5,62kg\n"
                          b"2026-12-10,Bench Press,5,135 lb\n")
    assert "weight holds numbers in more than one unit: 2 rows in kg, 1 row in lb" in warnings(page)
    assert page.page.input_value("#unit-weight_unit") == "kg"
    send(page)
    body = sent(page)
    assert body["units"]["weight_unit"] == "kg"
    # Each set as written, with its own unit where it is not the send's: Spotter converts it once (the owner's ruling
    # of 2026-12-20), so the bench is stored at 135 lb in kg, never at 135 kg and never converted twice
    weights = {x["exercise"]: (float(x["weight"]), {**body["units"], **(r.get("units") or {}),
                                                    **(x.get("units") or {})}["weight_unit"])
               for r in body["rows"] for x in r["sets"]}
    assert weights["Back Squat"] == (62, "kg") and weights["Bench Press"] == (135, "lb"), weights
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    assert "Imported" in page.page.inner_text("main"), page.page.inner_text("main")[:600]
    stored = {name: kg for _, _, name, _, kg, *_ in every_set(served.user_id)}
    assert stored == {"Back Squat": 62, "Bench Press": rules.keep(135 * LB, 2)}, stored


# ---------------------------------------------------------------- a range where one number goes

def test_a_range_of_reps_leaves_its_row_out_with_a_count_unless_the_person_maps_it(page, served):
    data = b"date,exercise,reps,weight_kg\n2026-12-10,Back Squat,8-10,100\n2026-12-10,Bench Press,5,60\n"
    pick(page, "log.csv", data)
    assert page.page.input_value("#ranges-0") == "out"
    send(page)
    body = sent(page)
    assert [x["exercise"] for r in body["rows"] for x in r["sets"]] == ["Bench Press"]
    assert {"reason": "A range, such as 8-10, where one number goes", "rows": 1} in body["left_out"]
    page.page.goto(f"{served.base_url}/settings/import")
    pick(page, "log.csv", data)
    page.page.select_option("#ranges-0", "low")
    send(page)
    assert {x["exercise"]: x["reps"] for r in sent(page)["rows"] for x in r["sets"]} == {"Back Squat": "8",
                                                                                          "Bench Press": "5"}


# ---------------------------------------------------------------- more cells than the header

def test_a_row_whose_cells_past_the_header_are_empty_is_read(page, served):
    pick(page, "log.csv", b"date,exercise,reps,weight_kg\n2026-12-10,Back Squat,5,100,\n2026-12-10,Bench Press,5,60,,\n")
    send(page)
    assert sorted(x["exercise"] for r in staged_rows(served.user_id) for x in r["sets"]) == ["Back Squat", "Bench Press"]


def test_cells_past_the_header_holding_values_leave_the_row_out_and_the_reason_leads(page, served):
    pick(page, "log.csv", b"date,exercise,reps,weight_kg\n2026-12-10,Back Squat,5,100,8\n2026-12-10,Bench Press,5,60,7\n")
    said = problem_after_go(page)
    assert said.startswith("Nothing to import: every row was left out. A row with values in more cells than its "
                           "header names, so its columns cannot be told: 2 rows."), said
    assert "No row could be made" not in said and page.posts == []


def test_some_rows_with_values_past_the_header_are_counted_and_the_rest_sent(page, served):
    pick(page, "log.csv", b"date,exercise,reps,weight_kg\n2026-12-10,Back Squat,5,100,8\n2026-12-10,Bench Press,5,60,\n")
    send(page)
    body = sent(page)
    assert [x["exercise"] for r in body["rows"] for x in r["sets"]] == ["Bench Press"]
    assert {"reason": "A row with values in more cells than its header names, so its columns cannot be told",
            "rows": 1} in body["left_out"]


# ---------------------------------------------------------------- the rehearsal's files, cold

COLD = ["fitbod_export.csv", "garmin_activities.csv", "loseit_food.csv", "my_spreadsheet.csv", "strong_export.csv"]


@pytest.mark.skipif(not SAMPLES.is_dir(), reason="the rehearsal's sample files are not on this machine")
@pytest.mark.parametrize("name", COLD)
def test_each_rehearsal_file_read_cold_records_what_it_writes(page, served, name):
    """Each file picked and previewed with no choice made: what the page guessed, then what the preview would write,
    what it left out and why, or what it asked first. Only what no rule leaves in question is asserted: no value of a
    file is sent as a column name, and nothing is sent before the person previews."""
    path = SAMPLES / name
    if not path.is_file():
        pytest.skip(f"{name} is not in the samples folder")
    pick(page, name, path.read_bytes())
    p = page.page
    headers = p.locator(".map-columns th label").all_inner_texts()
    guessed = {h: p.input_value(f"#field-0-{c}") for c, h in enumerate(headers)}
    kind, form = p.input_value("#kind-0"), p.input_value("#format-0") if p.locator("#format-0").count() else None
    units = {u: p.input_value(f"#unit-{u}") for u in ("weight_unit", "distance_unit", "length_unit")
             if p.locator(f"#unit-{u}").count()}
    print(f"RECORD {name}: tags {tags(page)}, kind {kind}, dates {form}, units {units}, fields "
          f"{ {h: f for h, f in guessed.items() if f != 'skip'} }, said {warnings(page)!r}")
    assert page.posts == []
    p.click("#import-go")
    p.wait_for_function("() => location.search.includes('batch=') || !document.querySelector('#import-map-problem')"
                        "?.hidden || document.querySelector('#import-ranges button')")
    if "batch=" not in p.url:
        asked = p.inner_text("#import-map-problem") if p.is_visible("#import-map-problem") else "ranges offered"
        print(f"RECORD {name}: asked before anything was sent: {asked!r}")
        assert page.posts == []
        return
    batch = int(p.url.split("batch=")[1].split("&")[0])
    body = sent(page)
    view = import_file.view(served.user_id, batch)
    groups = {g["key"]: (g["rows"], g["examples"][:2]) for g in view["groups"] if g["rows"]}
    kinds = {}
    for r in staged_rows(served.user_id):
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + (sum(x.get("times", 1) for x in r["sets"]) if "sets" in r else 1)
    print(f"RECORD {name}: sent {len(body['rows'])} rows {kinds} in {body['units']}; left out on the page "
          f"{body['left_out']}; the preview writes {view['writes']}: {groups}; own exercises {view.get('own', [])[:3]}")
    names = [h for x in body.get("shapes", []) + body.get("mappings", []) for h in x["headers"]]
    first = path.read_text(encoding="utf-8").splitlines()[1].split(",")
    assert not [v for v in first if v.strip() and v in names], "a value of the file was sent as a column name"
