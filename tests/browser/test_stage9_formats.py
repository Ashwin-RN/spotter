"""The import page and the files people really have (Stage 9, job T-P), in Chromium: the owner's rule for this pass is
that a legitimate history is never turned away. Each test is one shape a real export takes: dates and times written
other ways, numbers with a thousands separator or a decimal comma, units inside the cells, a weight column that changes
unit partway, title lines, repeated headers, totals rows, wide files, other encodings, headers in other languages, and
the faults the rehearsal found (a vendor label with no vendor signature, counts with no thousands separator, a mapping's
names dropped unsaid). The standing rules hold for every new reading: two readings that give other numbers are asked,
never guessed, and a unit belongs to its column. Every input is made here from synthetic data. Nothing reaches the
network."""

import pytest

from .test_import_page import pick, send, staged_rows, tags
from .test_stage9_review_probes import bodies, go, said, unit

WEIGHTS = "Date,Weight\n" + "".join(f"2026-11-{d:02d},{v}\n" for d, v in zip(
    range(1, 11), ("80.1", "80.2", "80.3", "80.4", "80.5", "177.2", "177.4", "177.6", "177.8", "178.0")))


def field(w, file: int, col: int) -> str:
    return w.page.input_value(f"#field-{file}-{col}")


def shown(w) -> str:
    return w.page.inner_text("#import-map")


def rows_of(w, kind: str) -> list[dict]:
    return [r for r in bodies(w)[-1]["rows"] if r["kind"] == kind]


def weigh_ins(w) -> list[tuple[str, str, str]]:
    body = bodies(w)[-1]
    return [(r["date"], r["weight"], unit(body, r, "weight_unit")) for r in body["rows"] if r["kind"] == "bodyweight"]


def foods(w) -> list[dict]:
    return [e for r in rows_of(w, "food_entry") for e in r["entries"]]


def left_out(w) -> dict[str, int]:
    return {x["reason"]: x["rows"] for x in bodies(w)[-1]["left_out"]}


# ---------------------------------------------------------------- 1. dates and times

def test_year_first_with_slashes_is_read(page, served):
    pick(page, "w.csv", b"Date,Weight (kg)\n2026/12/09,80\n2026/12/10,80.5\n")
    assert page.page.input_value("#format-0") != ""
    assert go(page) is not None
    assert [d[:10] for d, _, _ in weigh_ins(page)] == ["2026-12-09", "2026-12-10"]


def test_day_month_year_with_dots_is_read_and_a_tie_is_asked(page, served):
    pick(page, "w.csv", b"Date,Weight (kg)\n09.12.2026,80\n13.11.2026,81\n")
    assert go(page) is not None
    assert sorted(d[:10] for d, _, _ in weigh_ins(page)) == ["2026-11-13", "2026-12-09"]


@pytest.mark.parametrize("cells, days", [
    (("3 Jan 2021", "14 February 2021", "1 Sept 2021"), ["2021-01-03", "2021-02-14", "2021-09-01"]),
    (("January 3, 2021", "February 14, 2021", "Sep 1, 2021"), ["2021-01-03", "2021-02-14", "2021-09-01"]),
])
def test_month_names_short_and_long_are_read(page, served, cells, days):
    pick(page, "w.csv", ("Date,Weight (kg)\n" + "".join(f'"{c}",80\n' for c in cells)).encode())
    assert go(page) is not None
    assert sorted(d[:10] for d, _, _ in weigh_ins(page)) == days


def test_a_time_with_am_or_pm_in_the_date_cell_is_read(page, served):
    pick(page, "w.csv", b"Date,Weight (kg)\n12/10/2026 7:30 AM,80\n12/13/2026 7:30 PM,81\n12/14/2026 12:05 AM,82\n")
    assert page.page.input_value("#format-0") == "mdy"
    assert go(page) is not None
    assert [d[:16] for d, _, _ in weigh_ins(page)] == ["2026-12-10T07:30", "2026-12-13T19:30", "2026-12-14T00:05"]


def test_a_time_with_am_or_pm_in_its_own_column_is_read_with_the_date(page, served):
    pick(page, "w.csv", b"Date,Time,Weight (kg)\n2026-12-10,7:30 AM,80\n2026-12-11,9:15 PM,81\n")
    assert field(page, 0, 1) == "time"
    assert go(page) is not None
    assert [d[:16] for d, _, _ in weigh_ins(page)] == ["2026-12-10T07:30", "2026-12-11T21:15"]


def test_an_iso_time_with_an_offset_keeps_the_date_as_written(page, served):
    pick(page, "w.csv", b"Date,Weight (kg)\n2026-12-10T01:30:00+05:30,80\n2026-12-11T23:30:00-08:00,81\n")
    assert go(page) is not None
    sent = [d for d, _, _ in weigh_ins(page)]
    assert sent == ["2026-12-10T01:30:00+05:30", "2026-12-11T23:30:00-08:00"], sent
    assert sorted(r["date"][:10] for r in staged_rows(served.user_id)) == ["2026-12-10", "2026-12-11"]


def test_a_day_or_month_tie_with_a_time_beside_it_is_still_asked(page, served):
    pick(page, "w.csv", b"Date,Weight (kg)\n03.04.2026 7:30 AM,80\n05.06.2026 8:00 PM,81\n")
    assert page.page.input_value("#format-0") == ""
    assert "could be day first" in shown(page)


# ---------------------------------------------------------------- 2. numbers

def test_a_thousands_separator_in_a_whole_number_column_is_read(page, served):
    pick(page, "steps.csv", b'Date,Steps\n2026-12-10,"10,000"\n2026-12-11,"8,532"\n')
    assert go(page) is not None
    assert [r["value"] for r in rows_of(page, "measurement")] == ["10000", "8532"]


def test_a_decimal_comma_in_a_semicolon_file_is_read(page, served):
    pick(page, "w.csv", b"Date;Weight (kg)\n2026-12-10;82,5\n2026-12-11;82,7\n")
    assert go(page) is not None
    assert [v for _, v, _ in weigh_ins(page)] == ["82.5", "82.7"]


def test_dots_for_thousands_beside_a_decimal_comma_are_read(page, served):
    pick(page, "food.csv", "Date;Meal;Food;Calories\n2026-12-10;Lunch;Rice;1.250,5\n2026-12-10;Dinner;Soup;82,5\n".encode())
    assert go(page) is not None
    assert [e["kcal"] for e in foods(page)] == ["1250.5", "82.5"]


def test_a_comma_the_column_settles_as_thousands_is_read(page, served):
    pick(page, "food.csv", b'Date,Meal,Food,Calories\n2026-12-10,Lunch,Rice,"1,250"\n2026-12-10,Dinner,Soup,1100\n')
    assert go(page) is not None
    assert [e["kcal"] for e in foods(page)] == ["1250", "1100"]


def test_a_comma_the_column_does_not_settle_is_asked_once_with_the_files_own_example(page, served):
    pick(page, "food.csv", b'Date,Meal,Food,Calories,Protein\n2026-12-10,Lunch,Rice,"1,250",20\n'
                           b'2026-12-10,Dinner,Soup,650,"1,125"\n')
    asked = page.page.locator("#numbers-0")
    assert asked.count() == 1 and "1,250" in shown(page)
    assert go(page) is None and "1,250" in said(page) and bodies(page) == []
    asked.select_option("thousands")
    assert go(page) is not None
    assert [(e["kcal"], e["protein_g"]) for e in foods(page)] == [("1250", "20"), ("650", "1125")]


def test_a_column_that_writes_numbers_two_ways_is_refused_with_the_reason(page, served):
    pick(page, "food.csv", b'Date,Meal,Food,Calories\n2026-12-10,Lunch,Rice,"1,250.5"\n2026-12-10,Dinner,Soup,"82,5"\n')
    assert go(page) is None and bodies(page) == []
    assert "Calories" in said(page) and "1,250.5" in said(page) and "82,5" in said(page)


# ---------------------------------------------------------------- 3. units inside cells

def test_a_column_whose_cells_change_unit_sends_each_row_in_its_own(page, served):
    pick(page, "w.csv", b"Date,Weight\n2026-12-10,80 kg\n2026-12-11,80.2 kg\n2026-12-12,176 lb\n")
    assert go(page) is not None
    assert [(v, u) for _, v, u in weigh_ins(page)] == [("80", "kg"), ("80.2", "kg"), ("176", "lb")]


def test_times_and_distances_with_units_in_the_cells_are_read(page, served):
    pick(page, "runs.csv", b"Date,Activity,Time,Distance\n2026-12-10,Outdoor Run,45 min,5 km\n"
                           b"2026-12-11,Outdoor Run,1:02:30,10 km\n")
    assert go(page) is not None
    body = bodies(page)[-1]
    got = [(float(r["minutes"]), r["distance"], unit(body, r, "distance_unit")) for r in body["rows"]]
    assert got == [(45.0, "5", "km"), (62.5, "10", "km")], got


@pytest.mark.parametrize("csv, sent", [
    (b"Date,Weight\n2026-12-10,12 st 4 lb\n2026-12-11,12st 4\n", [("12 st 4 lb", "st_lb"), ("12st 4", "st_lb")]),
    (b"Date,Weight (st)\n2026-12-10,12.4\n2026-12-11,12.5\n", [("12.4", "st"), ("12.5", "st")]),
])
def test_stone_is_sent_in_stones_never_read_as_kg_or_lb(page, served, csv, sent):
    pick(page, "w.csv", csv)
    assert page.page.input_value("#unit-weight_unit") == "st"
    assert go(page) is not None
    assert [(v, u) for _, v, u in weigh_ins(page)] == sent


# ---------------------------------------------------------------- 4. a bare weight column that jumps

def test_rows_that_look_like_another_unit_are_named_and_the_preview_waits_for_a_choice(page, served):
    pick(page, "w.csv", WEIGHTS.encode())
    page.page.select_option("#unit-weight_unit", "kg")
    text = shown(page)
    assert "177.2" in text and "178" in text and "7 to 11" in text, text
    assert go(page) is None and bodies(page) == []
    assert "choose" in said(page).lower()
    page.page.select_option("#jump-0-1", "other")
    assert go(page) is not None
    sent = weigh_ins(page)
    assert [(v, u) for _, v, u in sent] == [(v, "kg") for v in ("80.1", "80.2", "80.3", "80.4", "80.5")] + [
        (v, "lb") for v in ("177.2", "177.4", "177.6", "177.8", "178.0")], sent


def test_rows_that_look_like_another_unit_can_be_left_out_and_are_counted(page, served):
    pick(page, "w.csv", WEIGHTS.encode())
    page.page.select_option("#unit-weight_unit", "kg")
    page.page.select_option("#jump-0-1", "out")
    assert go(page) is not None
    assert [v for _, v, _ in weigh_ins(page)] == ["80.1", "80.2", "80.3", "80.4", "80.5"]
    assert any("another unit" in r and n == 5 for r, n in left_out(page).items()), left_out(page)


# ---------------------------------------------------------------- 5. file shape

def test_a_title_line_and_a_blank_line_above_the_header_are_passed_over_and_said(page, served):
    pick(page, "w.csv", b"My weight log\n\nDate,Weight (kg)\n2026-12-10,80\n2026-12-11,81\n")
    assert [field(page, 0, c) for c in (0, 1)] == ["date", "weight"]
    assert "My weight log" in shown(page)
    assert go(page) is not None and len(weigh_ins(page)) == 2


def test_a_title_line_above_a_semicolon_header_does_not_choose_the_comma(page, served):
    # the title holds no mark and the decimal commas outnumber nothing on the header line: the semicolons are the
    # columns
    pick(page, "w.csv", "Mein Gewicht\n\nDatum;Gewicht (kg);Notizen\n13.12.2026;82,5;gut\n14.12.2026;82,7;gut\n".encode())
    assert [field(page, 0, c) for c in (0, 1, 2)] == ["date", "weight", "skip"]  # a weigh-in keeps no notes
    page.page.check("#words-0")
    assert go(page) is not None
    assert [(d[:10], v, u) for d, v, u in weigh_ins(page)] == [("2026-12-13", "82.5", "kg"), ("2026-12-14", "82.7", "kg")]


def test_a_header_repeated_inside_the_file_is_left_out_with_its_own_reason(page, served):
    pick(page, "w.csv", b"Date,Weight (kg)\n2026-12-10,80\nDate,Weight (kg)\n2026-12-11,81\n")
    assert go(page) is not None and len(weigh_ins(page)) == 2
    assert any("column names" in r and n == 1 for r, n in left_out(page).items()), left_out(page)


def test_a_totals_row_at_the_end_is_left_out_with_its_reason_and_counted(page, served):
    pick(page, "food.csv", b"Date,Meal,Food,Calories\n2026-12-10,Lunch,Rice,300\n2026-12-10,Dinner,Soup,95\n"
                           b"Total,,,395\nAverage,,,197.5\n")
    assert go(page) is not None
    assert [e["kcal"] for e in foods(page)] == ["300", "95"]
    assert any("total" in r.lower() and n == 2 for r, n in left_out(page).items()), left_out(page)


def test_two_columns_with_one_name_are_told_apart_and_either_can_be_mapped(page, served):
    pick(page, "w.csv", b"Date,Weight (kg),Weight (kg)\n2026-12-10,80,81\n")
    labels = page.page.locator(".map-columns th label").all_inner_texts()
    assert "Weight (kg) (2)" in labels
    page.page.select_option("#field-0-1", "skip")
    page.page.select_option("#field-0-2", "weight")
    assert go(page) is not None
    assert [v for _, v, _ in weigh_ins(page)] == ["81"]


def test_a_wide_file_keeps_its_left_out_columns_folded_at_phone_width(page, served):
    page.page.set_viewport_size({"width": 390, "height": 844})
    names = ["Date", "Exercise", "Reps", "Weight (kg)", "Notes"] + [f"Extra {k}" for k in range(35)]
    row = ["2026-12-10", "Back Squat", "5", "100", "Easy"] + ["x"] * 35
    pick(page, "wide.csv", (",".join(names) + "\n" + ",".join(row) + "\n").encode())
    assert [field(page, 0, c) for c in range(5)] == ["date", "exercise", "reps", "weight", "notes"]
    toggle = page.page.locator("#unused-0")
    assert toggle.count() == 1 and toggle.get_attribute("aria-expanded") == "false"
    assert page.page.is_visible("#field-0-3") and not page.page.is_visible("#field-0-20")
    assert "35" in toggle.inner_text()
    toggle.click()
    assert page.page.is_visible("#field-0-20")


FOOD = "Date,Meal,Food,Calories\n2026-12-10,Lunch,Crème brûlée,300\n"


@pytest.mark.parametrize("encoding, said_as, data", [
    ("cp1252", "Windows-1252", FOOD.encode("cp1252")),
    ("utf-16 with its mark", "UTF-16", FOOD.encode("utf-16")),
    ("utf-16-le", "UTF-16", FOOD.encode("utf-16-le")),
    ("utf-16-be", "UTF-16", FOOD.encode("utf-16-be")),
])
def test_other_encodings_are_read_and_said(page, served, encoding, said_as, data):
    pick(page, "food.csv", data)
    assert said_as in page.page.inner_text("main"), encoding
    assert go(page) is not None
    assert [e["description"] for e in foods(page)] == ["Crème brûlée"]


def test_bytes_no_encoding_reads_are_refused_with_the_reason_and_never_shown(page, served):
    pick(page, "food.csv", b"Date,Meal,Food,Calories\n2026-12-10,Lunch,\x81\x8d\x8f\x90,300\n")
    problem = page.page.inner_text("#import-problem")
    assert "UTF-8" in problem and "UTF-16" in problem and "Windows-1252" in problem, problem
    assert page.page.is_hidden("#import-map") and page.posts == []


# ---------------------------------------------------------------- 6. headers in other languages

@pytest.mark.parametrize("csv, fields", [
    ("Datum;Übung;Sätze;Wiederholungen;Gewicht (kg);Notizen\n10.12.2026;Back Squat;3;5;82,5;gut\n",
     ["date", "exercise", "sets", "reps", "weight", "notes"]),
    ("Fecha,Ejercicio,Duración (min),Distancia (km)\n2026-12-10,Outdoor Run,30,5\n",
     ["date", "exercise", "minutes", "distance"]),
    ("Date,Exercice,Séries,Répétitions,Poids (kg)\n2026-12-10,Back Squat,3,5,80\n",
     ["date", "exercise", "sets", "reps", "weight"]),
    ("Data,Peso (kg)\n2026-12-10,80\n", ["date", "weight"]),
    ("Fecha,Calorías,Proteínas,Carbohidratos,Grasas\n2026-12-10,2000,120,200,70\n",
     ["date", "kcal", "protein_g", "carbs_g", "fat_g"]),
])
def test_headers_in_other_languages_are_guessed_and_confirmed_first(page, served, csv, fields):
    pick(page, "log.csv", csv.encode())
    assert [field(page, 0, c) for c in range(len(fields))] == fields
    box = page.page.locator("#words-0")
    assert box.count() == 1 and not box.is_checked()


def test_a_german_weight_file_with_a_decimal_comma_goes_in_once_confirmed(page, served):
    pick(page, "w.csv", "Datum;Gewicht (kg)\n13.12.2026;82,5\n14.12.2026;82,7\n".encode())
    assert go(page) is None and bodies(page) == []
    page.page.check("#words-0")
    assert go(page) is not None
    assert [(d[:10], v, u) for d, v, u in weigh_ins(page)] == [("2026-12-13", "82.5", "kg"), ("2026-12-14", "82.7", "kg")]


# ---------------------------------------------------------------- 7. the rehearsal's faults

def test_a_two_column_date_and_weight_file_gets_no_vendor_label(page, served):
    pick(page, "w.csv", b"Date,Weight\n2026-12-10,80 kg\n")
    assert not any("MyFitnessPal" in t for t in tags(page)), tags(page)
    assert "MyFitnessPal" not in shown(page)
    assert go(page) is not None and bodies(page)[-1]["source"] is None


def test_counts_past_999_carry_a_thousands_separator(page, served):
    lines = ["Date,Weight (kg)"] + [f"2026-{9 + k // 1000:02d}-{1 + (k % 1000) // 40:02d}T{(k % 40) // 2:02d}:{(k % 2) * 30:02d},80"
                                    for k in range(1100)]
    pick(page, "w.csv", ("\n".join(lines) + "\n").encode())
    send(page)
    main = page.page.inner_text("main")
    assert "1,100" in main and "1100" not in main, main[:1500]
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    main = page.page.inner_text("main")
    assert "1,100 rows were written" in main, main[:1500]


def test_names_a_saved_mapping_cannot_hold_are_said(page, served):
    names = [f"Zorbo Move {k:03d} with a long name to fill the room {k:03d}" for k in range(250)]
    pick(page, "log.csv", ("Date,Exercise,Reps,Weight (kg)\n" + "".join(f"2024-12-01,{n},5,40\n" for n in names)).encode())
    text = shown(page)
    assert "250" in text and "not saved with this mapping" in text, text[-1500:]


def test_the_counts_on_the_preview_page_are_drawn_through_the_count_format():
    """The template shows each count of a preview through show("count"): a raw 7308 never reaches the page."""
    from app.config import ROOT
    text = (ROOT / "app" / "templates" / "import_file.html").read_text(encoding="utf-8")
    for raw in ("{{ view.quota.imported }}", "{{ view.quota.limit }}", "{{ group.rows }}", "{{ view.counts.ready }}",
                "{{ view.writes }}"):
        assert raw not in text, raw
