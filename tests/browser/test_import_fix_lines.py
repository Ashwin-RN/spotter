"""The P6 fix round's browser side of the import page, in Chromium, each on a small synthetic file shaped like a file of
the owner's rehearsal, never one of them copied in:

- a file whose rows are wider than its column names, with values past them, is said once for the whole file, with the
  count and one line, and can be read at its row width; read as before by default (G1, the owner's ruling 4);
- every reason a row was left out carries the file lines of its rows and their days (left_lines, G2);
- every sent row carries the file lines it is made of (row_lines), and a row whose mapped number cannot be read is left
  out alone, with its line, before its session or day of food is made (G3, the owner's ruling 5);
- the names step says the choice once one is made, never "choose one" (G6c).

Each test reads what the page posts (the rows field), so it holds whether or not the server takes the two new fields
yet: a click on Preview posts the rows, and the page the server answers with is not read."""

from playwright.sync_api import TimeoutError as PlaywrightTimeout

from app import db, services
from app.services import import_file

from .test_import_own import rows_field
from .test_import_page import names_shown, ok, pick, spotter_reads

WIDE_REASON = "A row with values in more cells than its header names, so its columns cannot be told"
SHORT_REASON = "A row with fewer cells than its header names, so its columns cannot be told"


def posted(page) -> dict:
    """Preview clicked: the rows field the page posted (the server's answer is not read)."""
    before = len(page.posts)
    try:
        with page.page.expect_navigation(), page.page.expect_request(lambda r: r.method == "POST", timeout=10_000):
            page.page.click("#import-go")
    except PlaywrightTimeout:
        raise AssertionError("Preview posted nothing: " + page.page.inner_text("#import-map-problem")) from None
    assert len(page.posts) == before + 1
    return rows_field(page.posts[-1])


def problem_after_go(page) -> str:
    page.page.click("#import-go")
    return page.page.inner_text("#import-map-problem")


def sets_of(body: dict) -> list[dict]:
    return [x for r in body["rows"] if r["kind"] == "lift_session" for x in r["sets"]]


def lines_for(body: dict, reason: str) -> dict:
    [item] = [x for x in body.get("left_lines", []) if x["reason"] == reason]
    return item


# ---------------------------------------------------------------- G1: rows wider than the names

# Shaped like Strong's export in the rehearsal: the app writes an empty cell before Seconds that its names do not name,
# so every row is one cell wider than the 9 names and a time lands under Notes; one row's note holds a comma outside
# quotes, one cell wider again.
STRONG = (b"Date,Workout Name,Exercise Name,Set Order,Weight,Reps,Seconds,Notes,RPE\n"
          b"2026-09-02 18:12:05,Push A,Bench Press,1,60,10,,,,8\n"
          b"2026-09-02 18:12:05,Push A,Bench Press,2,62.5,8,,,,9\n"
          b"2026-09-02 18:12:05,Push A,Plank,1,0,0,,60,,\n"
          b"2026-09-03 07:00:00,Legs,Back Squat,1,100,5,,,felt heavy, slow,7\n"
          b"2026-09-03 07:00:00,Legs,Back Squat,2,100,5,,,,\n")


def width_note(page) -> str:
    return page.page.inner_text("#width-note-0")


def test_rows_wider_than_the_names_are_said_for_the_whole_file_with_a_line_and_read_as_before(page, served):
    pick(page, "strong.csv", STRONG)
    said = width_note(page)
    assert said.startswith("5 rows hold more cells than its 9 column names, 3 of them with values past them: a stray "
                           "delimiter or a comma outside quotes may have moved values one column on. Line 2 reads: "
                           "2026-09-02 18:12:05,Push A,Bench Press,1,60,10,,,,8."), said
    assert ("As read now, 3 rows with values past the names are left out, and the other 2 wide rows are read by the "
            "names, their empty cells past them dropped.") in said, said  # nothing cut unsaid
    assert page.page.input_value("#width-0") == "names"  # today's reading stays the default
    page.page.select_option("#unit-weight_unit", "kg")
    body = posted(page)
    assert {"reason": WIDE_REASON, "rows": 3} in body["left_out"]
    assert lines_for(body, WIDE_REASON) == {"reason": WIDE_REASON, "lines": [2, 3, 5],
                                            "dates": ["2026-09-02", "2026-09-03"]}
    assert [(x["exercise"], x["weight"], x.get("reps")) for x in sets_of(body)] == [("Back Squat", "100", "5")]


def test_read_at_its_row_width_every_set_is_read_once_the_columns_are_given(page, served):
    pick(page, "strong.csv", STRONG)
    page.page.select_option("#width-0", "width")
    said = width_note(page)
    assert ("Read at its row width: 11 columns, the 2 past the names named by their place, and 4 rows shorter than "
            "that are read with their last cells empty.") in said, said
    labels = page.page.locator(".map-columns th label").all_inner_texts()
    assert labels[-2:] == ["Column 10", "Column 11"] and len(labels) == 11
    # The first values beside each column show where the values sit: the person gives each column its field.
    page.page.select_option("#field-0-6", "skip")  # the app's empty column, under the name Seconds
    page.page.select_option("#field-0-7", "seconds")  # the times, under the name Notes
    page.page.select_option("#field-0-8", "notes")
    page.page.select_option("#unit-weight_unit", "kg")
    body = posted(page)
    assert not [x for x in body["left_out"] if "cells" in x["reason"]], body["left_out"]
    assert [(x["exercise"], x["weight"], x.get("reps"), x.get("time_s")) for x in sets_of(body)] == [
        ("Bench Press", "60", "10", None), ("Bench Press", "62.5", "8", None), ("Plank", "0", None, "60"),
        ("Back Squat", "100", "5", None)] and [x.get("times", 1) for x in sets_of(body)] == [1, 1, 1, 2]
    assert body["mappings"][0]["headers"][-2:] == ["Column 10", "Column 11"]  # the columns the person mapped


def test_reading_by_the_names_again_puts_the_file_back_as_at_first(page, served):
    pick(page, "strong.csv", STRONG)
    page.page.select_option("#width-0", "width")
    page.page.select_option("#width-0", "names")
    assert len(page.page.locator(".map-columns th label").all_inner_texts()) == 9
    assert "As read now, 3 rows" in width_note(page)


def test_any_file_with_a_comma_outside_quotes_is_said_too(page, served):
    """Not Strong's shape: a food file whose one description holds a comma outside quotes."""
    pick(page, "food.csv", b"Date,Food,Meal,Calories\n2026-09-01,Rice, beans,Lunch,400\n2026-09-01,Apple,Snack,95\n")
    said = width_note(page)
    assert said.startswith("1 row holds more cells than its 4 column names, with values past them") and \
        "Line 2 reads: 2026-09-01,Rice, beans,Lunch,400." in said, said
    body = posted(page)
    assert body["left_out"] == [{"reason": WIDE_REASON, "rows": 1}]
    assert [e["description"] for r in body["rows"] for e in r["entries"]] == ["Apple"]


def test_a_file_with_no_header_row_is_judged_by_its_first_row(page, served):
    pick(page, "w.txt", b"2026-12-10,80.1\n2026-12-11,80.0,7\n2026-12-12,79.9\n")
    assert page.page.inner_text("#width-note-0").startswith(
        "1 row holds more cells than the 2 cells of its first row, with values past them")


def test_cells_past_the_names_that_are_all_empty_say_nothing(page, served):
    pick(page, "log.csv", b"date,exercise,reps,weight_kg\n2026-12-10,Back Squat,5,100,\n2026-12-10,Bench Press,5,60,,\n")
    assert page.page.locator("#width-0").count() == 0 and page.page.locator("#width-note-0").count() == 0


# ---------------------------------------------------------------- G2: where the rows left out were

# Shaped like Lose It's export in the rehearsal: some rows one nutrient short, so their columns cannot be told. A
# blank line counts as a line, as a spreadsheet numbers it; the column names come again further down.
LOSEIT = (b"Date,Name,Type,Quantity,Units,Calories,Fat (g),Protein (g)\n"
          b"2026-09-01,Oatmeal,Breakfast,1,serving,320,6,12\n"
          b"2026-09-01,Coffee,Breakfast,1,cup,5,0\n"
          b"\n"
          b"2026-09-02,Salad,Lunch,1,serving,420,18,45\n"
          b"2026-09-03,Toast,Breakfast,2,slice,180,4\n"
          b"2026-09-03,Soup,Dinner,1,bowl,250,8,12\n"
          b"Date,Name,Type,Quantity,Units,Calories,Fat (g),Protein (g)\n"
          b"2026-09-03,Tea,Snack,1,cup,2,0,0\n")


def test_each_reason_left_out_names_the_lines_and_days_of_its_rows(page, served):
    pick(page, "loseit.csv", LOSEIT)
    body = posted(page)
    # left_out keeps its shape: a reason and a count, nothing more
    assert all(set(x) == {"reason", "rows"} for x in body["left_out"]), body["left_out"]
    assert {"reason": SHORT_REASON, "rows": 2} in body["left_out"]
    assert lines_for(body, SHORT_REASON) == {"reason": SHORT_REASON, "lines": [3, 6],
                                             "dates": ["2026-09-01", "2026-09-03"]}
    repeated = "The column names repeated inside the file"
    assert {"reason": repeated, "rows": 1} in body["left_out"]
    assert lines_for(body, repeated) == {"reason": repeated, "lines": [8], "dates": []}
    assert [r["date"] for r in body["rows"]] == ["2026-09-01", "2026-09-02", "2026-09-03"]
    assert body["row_lines"] == [[[2, 2]], [[5, 5]], [[7, 7], [9, 9]]]


def test_a_reason_keeps_its_first_10_lines_and_10_days(page, served):
    rows = [f"2026-09-{d:02d},Back Squat,5,{'heavy' if d % 2 else 100}" for d in range(1, 25)]
    pick(page, "log.csv", ("date,exercise,reps,weight_kg\n" + "\n".join(rows) + "\n").encode())
    body = posted(page)
    reason = "A row whose weight_kg is not a number Spotter can read"
    assert {"reason": reason, "rows": 12} in body["left_out"]
    item = lines_for(body, reason)
    assert item["lines"] == [2, 4, 6, 8, 10, 12, 14, 16, 18, 20]
    assert item["dates"] == [f"2026-09-{d:02d}" for d in range(1, 21, 2)]


def test_a_time_with_its_zone_is_named_on_the_persons_own_day(page, served):
    """The person's zone is UTC here (served): 23:30 at -05:00 on 1 September is 04:30 on 2 September for them, the
    day Spotter places the row on, never the day as written."""
    pick(page, "runs.csv", b"Date,Activity,Distance (km),Time\n2026-09-01T23:30:00-05:00,Outdoor Run,5,half an hour\n"
                           b"2026-09-02T06:00:00Z,Outdoor Run,5,0:30:00\n2026-09-03T06:00:00Z,Outdoor Run,5,0:31:00\n"
                           b"2026-09-04T06:00:00Z,Outdoor Run,5,0:29:00\n")
    body = posted(page)
    item = lines_for(body, "A row whose Time is not a number Spotter can read")
    assert item == {"reason": "A row whose Time is not a number Spotter can read", "lines": [2],
                    "dates": ["2026-09-02"]}
    assert body["row_lines"] == [[[3, 3]], [[4, 4]], [[5, 5]]]


# ---------------------------------------------------------------- G3: the lines of each row sent, and one bad cell

# Shaped like the rehearsal's own spreadsheet: day-first dates with 2-digit years, weights with kg beside them, and
# one set whose weight is written as "20kg db".
SHEET = (b"date,ex,sets,reps,wt,notes\n"
         b"13/9/26,Back Squat,4,5,100kg,knees better\n"
         b"13/9/26,Leg Press,3,8,180kg,\n"
         b"13/9/26,Hack Squat,2,10,20kg db,\n"
         b"13/9/26,Bench Press,2,15,60.,\n")


def test_one_unreadable_weight_leaves_its_line_out_and_the_rest_of_the_session_is_sent(page, served):
    pick(page, "sheet.csv", SHEET)
    body = posted(page)
    reason = "A row whose wt is not a number Spotter can read"
    assert body["left_out"] == [{"reason": reason, "rows": 1}]
    assert body["left_lines"] == [{"reason": reason, "lines": [4], "dates": ["2026-09-13"]}]
    [session] = body["rows"]
    assert [(x["exercise"], x["weight"], x.get("times", 1)) for x in session["sets"]] == [
        ("Back Squat", "100", 4), ("Leg Press", "180", 3), ("Bench Press", "60.", 2)]  # 60. reads in Spotter: sent
    assert body["row_lines"] == [[[2, 3], [5, 5]]]


SHAPES = {  # one file of each kind, each with one row whose mapped number cannot be read and two that can
    "food": (b"Date,Food,Meal,Calories,Protein (g)\n2026-09-01,Rice,Lunch,300 kcal,5\n2026-09-01,Dal,Lunch,200,12\n"
             b"2026-09-01,Curd,Lunch,90,lots\n2026-09-01,Apple,Lunch,95,0\n",
             ["A row whose Calories is not a number Spotter can read",
              "A row whose Protein (g) is not a number Spotter can read"], [[[3, 3], [5, 5]]]),
    "cardio": (b"Date,Activity,Distance (km),Time\n2026-09-01,Outdoor Run,5,0:30:00\n"
               b"2026-09-02,Outdoor Run,five,0:31:00\n2026-09-03,Outdoor Run,5,0:29:00\n",
               ["A row whose Distance (km) is not a number Spotter can read"], [[[2, 2]], [[4, 4]]]),
    "body": (b"Date,Weight (kg),Steps\n2026-09-01,80.1,9000\n2026-09-02,80.0,10k\n2026-09-03,79.9 kgs,8000\n",
             ["A row whose Steps is not a number Spotter can read"],
             [[[2, 2]], [[2, 2]], [[4, 4]], [[4, 4]]]),
    "lift reps": (b"Date,Exercise,Reps,Weight (kg)\n2026-09-01,Back Squat,5,100\n2026-09-01,Back Squat,5 reps,100\n"
                  b"2026-09-01,Back Squat,3,110\n",
                  ["A row whose Reps is not a number Spotter can read"], [[[2, 2], [4, 4]]]),
    "lift time": (b"Date,Exercise,Reps,Weight (kg),Seconds\n2026-09-01,Plank,,0,60\n2026-09-01,Plank,,0,a minute\n"
                  b"2026-09-01,Plank,,0,45s\n",
                  ["A row whose Seconds is not a number Spotter can read"], [[[2, 2], [4, 4]]]),
}


def test_every_kind_leaves_out_only_the_row_whose_number_cannot_be_read(page, served):
    for kind, (data, reasons, runs) in SHAPES.items():
        page.page.goto(f"{served.base_url}/settings/import")
        pick(page, f"{kind}.csv", data)
        body = posted(page)
        assert [x["reason"] for x in body["left_out"]] == reasons, (kind, body["left_out"])
        assert all(x["rows"] == 1 for x in body["left_out"]), (kind, body["left_out"])
        assert body["row_lines"] == runs, (kind, body["row_lines"])
        assert len(body["row_lines"]) == len(body["rows"]), kind


def test_a_food_day_past_30_entries_sends_each_part_with_its_own_lines(page, served):
    foods = [f"2026-09-01,Item {k},Snack,{10 + k}" for k in range(35)]
    pick(page, "food.csv", ("Date,Food,Meal,Calories\n" + "\n".join(foods) + "\n").encode())
    body = posted(page)
    assert [len(r["entries"]) for r in body["rows"]] == [30, 5]
    assert body["row_lines"] == [[[2, 31]], [[32, 36]]]


def test_a_row_of_a_range_keeps_its_own_reason_and_its_line(page, served):
    pick(page, "log.csv", b"date,exercise,reps,weight_kg\n2026-12-10,Back Squat,8-10,100\n2026-12-10,Bench Press,5,60\n")
    body = posted(page)
    reason = "A range, such as 8-10, where one number goes"
    assert body["left_out"] == [{"reason": reason, "rows": 1}]
    assert body["left_lines"] == [{"reason": reason, "lines": [2], "dates": ["2026-12-10"]}]


def test_every_row_unreadable_says_check_the_mapping(page, served):
    pick(page, "log.csv", b"date,exercise,reps,weight_kg\n2026-12-10,Back Squat,5,heavy\n2026-12-10,Bench Press,5,light\n")
    said = problem_after_go(page)
    assert said.startswith("Nothing to import: every row was left out. A row whose weight_kg is not a number Spotter "
                           "can read: 2 rows. Check the mapping"), said
    assert page.posts == []


# ---------------------------------------------------------------- G6c: the names step says the choice

HEVY = b"""title,start_time,end_time,description,exercise_title,superset_id,exercise_notes,set_index,set_type,weight_kg,reps,distance_km,duration_seconds,rpe
Push,"12 Dec 2026, 18:00",,,Squat (Machine),,,0,normal,100,8,,,
"""


def test_a_name_kept_as_own_then_chosen_says_the_choice(page, served):
    pick(page, "hevy.csv", HEVY)
    says = names_shown(page)["Squat (Machine)"]["says"]
    assert says.endswith("Kept as your own exercise unless you choose one of them."), says
    page.page.get_by_label("Squat (Machine)", exact=True).select_option("Leg Press")
    says = names_shown(page)["Squat (Machine)"]["says"]
    assert says.startswith("Not on Spotter's list. Closest: ") and says.endswith(" You chose Leg Press."), says
    assert "unless you choose" not in says and "warn-line" not in page.page.get_attribute("#name-note-0", "class")
    page.page.get_by_label("Squat (Machine)", exact=True).select_option("-")
    assert names_shown(page)["Squat (Machine)"]["says"].endswith(" Its rows are left out.")


def ask_word(user_id: int) -> tuple[str, list[str]]:
    """A plain word Spotter asks about for this person: log asks when two or more of its candidates are in their
    history (rules._pick), so two rows are logged first. The candidates, in Spotter's own order."""
    how, _, choices = spotter_reads("row", "lift")
    assert how == "picked" and {"Barbell Row", "Dumbbell Row"} <= set(choices), (how, choices)
    ok(services.log_lifts(user_id, {"date": "2026-12-01", "sets": [
        {"exercise": "Barbell Row", "exact": True, "weight_kg": 60, "reps": 5},
        {"exercise": "Dumbbell Row", "exact": True, "weight_kg": 20, "reps": 8}]}, "web"))
    return "row", choices


def test_a_word_spotter_asks_about_says_choose_one_until_chosen(page, served):
    word, choices = ask_word(served.user_id)
    page.page.goto(f"{served.base_url}/settings/import")  # the page carries the history it reads names with
    pick(page, "log.csv", f"date,exercise,reps,weight_kg\n2026-12-10,{word},5,100\n".encode())
    assert names_shown(page)[word]["says"] == f"This word could be {', '.join(choices)}: choose one."
    page.page.get_by_label(word, exact=True).select_option(choices[1])
    says = names_shown(page)[word]["says"]
    assert says == f"This word could be {', '.join(choices)}. You chose {choices[1]}.", says


def test_a_choice_saved_with_the_mapping_is_said_as_the_choice(page, served):
    """The saved mapping of these columns holds the person's choice for a word Spotter asks about: the page says that
    choice, not "choose one"."""
    word, choices = ask_word(served.user_id)
    headers =["date", "exercise", "reps", "weight_kg"]
    with db.session_scope() as s:
        import_file._save_mappings(s, served.user_id, [{
            "headers": headers, "shape": "mapped", "kind": "lift", "fields": ["date", "exercise", "reps", "weight"],
            "zone": "local", "units": {"weight_unit": "kg"}, "options": {}, "date_format": "iso",
            "names": {"lift": {word: choices[0]}, "cardio": {}}}], db.utcnow())
    page.page.goto(f"{served.base_url}/settings/import")
    pick(page, "log.csv", f"{','.join(headers)}\n2026-12-10,{word},5,100\n".encode())
    shown = names_shown(page)[word]
    assert shown["chosen"] == choices[0]
    assert shown["says"] == (f"Your choice when you last sent this file. This word could be {', '.join(choices)}. "
                             f"You chose {choices[0]}."), shown["says"]
