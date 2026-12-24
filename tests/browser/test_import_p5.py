"""Stage 9, package P5, in Chromium: a Spotter export's manifest.csv and import_batches.csv read on the device (the one
for its format version, a newer one refused in plain words; the other shown as not imported, never replayed), the
round trip of an account with a published import, an undone one and its own exercises, and the shape of a file the
page did not recognise sent with no value and no model button. What the server holds is read back from the test
database."""

import csv
import io
import json
from datetime import date

from sqlalchemy import select

from app import db, import_store, services
from app.services import context_activity, exercises_own, export, import_shapes, import_undo
from tests import round_trip

from .test_import_own import rows_field
from .test_import_page import FIXTURES, OWN, names_shown, ok, pick, pick_file, send, staged_rows, tags, zipped
from tests.test_rebirth_import_batch import food, run, waist, weigh
from tests.test_rebirth_import_page import staged, yes


def zip_of(files: dict) -> bytes:
    return zipped({n: v.encode("utf-8") if isinstance(v, str) else v for n, v in files.items()})


def table(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def manifest(version: str) -> str:
    return f"format_version,file,rows\r\n{version},bodyweight.csv,2\r\n{version},README.txt,\r\n"


# ---------------------------------------------------------------- the manifest's version

def test_a_newer_export_format_is_refused_in_plain_words_and_nothing_is_sent(page):
    files = {"manifest.csv": manifest("3"), "bodyweight.csv": (FIXTURES / "spotter" / "bodyweight.csv").read_bytes()}
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    said = page.page.inner_text("#import-problem")
    assert "format 3, newer than this page reads (format 2 and older)" in said and "Nothing was read or sent" in said
    assert page.page.is_hidden("#import-map") and page.posts == []


def test_a_manifest_that_names_no_version_is_refused_too(page):
    files = {"manifest.csv": manifest("two"), "bodyweight.csv": (FIXTURES / "spotter" / "bodyweight.csv").read_bytes()}
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    assert "does not say which format" in page.page.inner_text("#import-problem") and page.posts == []


def test_format_2_is_read_and_the_manifest_and_the_record_of_imports_are_never_imported(page, served, make_user):
    them = make_user(time_zone="UTC").id
    batch = staged(them, weigh("2026-12-10", 80.5), run("2026-12-11"))
    ok(yes(them, batch))
    files = ok(export.export_data(them))["files"]
    assert {"manifest.csv", "import_batches.csv"} <= set(files)
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    assert set(tags(page)) == {"Spotter: recognised"}  # neither is "Not recognised"
    shown = page.page.inner_text("#import-map")
    assert "Not imported: a record of earlier imports." in shown
    assert "Read for the export's format version: nothing in it is imported." in shown
    send(page)
    rows = staged_rows(served.user_id)
    assert sorted(r["kind"] for r in rows) == ["bodyweight", "cardio_entry"]  # the entries, never the record
    sent = rows_field(page.posts[-1])
    assert {x["reason"] for x in sent["left_out"]} >= {"A record of earlier imports, not imported"}
    assert "The export's list of its files" not in {x["reason"] for x in sent["left_out"]}
    assert "shapes" not in sent  # every file was recognised


def test_a_file_the_manifest_names_is_spotters_whatever_it_holds_and_one_it_does_not_name_is_asked_about(page):
    """An export of a later day may hold a file this page has no words for: it is Spotter's, and nobody is asked what
    its columns are. A file someone put beside them is theirs, and is asked about."""
    new = "moon,tide\r\nfull,3\r\n"
    files = {"manifest.csv": manifest("2") + "2,tides.csv,1\r\n", "tides.csv": new, "mine.csv": new.replace("moon", "sun"),
             "bodyweight.csv": (FIXTURES / "spotter" / "bodyweight.csv").read_bytes()}
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    shown = {n: page.page.inner_text(f"section.map-file:has-text('{n}')") for n in ("tides.csv", "mine.csv")}
    assert "Spotter: recognised" in shown["tides.csv"] and "Not imported: another file of the export." in shown["tides.csv"]
    assert "Not recognised: say what each column is" in shown["mine.csv"]


def test_what_was_said_of_a_day_and_the_targets_had_are_named_as_not_imported(page, make_user):
    files = ok(export.export_data(make_user(time_zone="UTC").id))["files"]
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    shown = page.page.inner_text("#import-map")
    assert "Not imported: what you said of a day, such as a rest day or a missed workout." in shown
    assert "Not imported: the daily targets you had, with their dates." in shown and "another file" not in shown


# ---------------------------------------------------------------- the round trip

def rich_account(make_user) -> int:
    """A synthetic account that holds every kind of entry and every field the export writes for one: an own lift
    linked to a shared one, a session of reps, a hold's time and a carry's distance, weigh-ins in kg, in lb and with a
    time, a waist and water added in two parts, food with macros and a portion, an estimate, a saved food's servings,
    a food edited once, cardio with every number, a climb, and a published import beside an undone one."""
    them = make_user(time_zone="UTC").id
    ok(exercises_own.create(them, "Zorbo Sled Drive", "reps", "Sled Push", "web"))
    ok(services.log_lifts(them, {"date": "2026-12-09", "new_session": True, "notes": "Own day", "sets": [
        {"exercise": "Zorbo Sled Drive", "exact": True, "weight_kg": 80, "reps": 6},
        {"exercise": "Plank", "exact": True, "weight_kg": 0, "time_s": 60},
        {"exercise": "Farmer's Carry", "exact": True, "weight_kg": 24, "distance_m": 40, "time_s": 30},
        {"exercise": "Back Squat", "exact": True, "weight_kg": 100, "reps": 5}]}, "web"))
    ok(services.log_bodyweight(them, {"kg": 81.3, "date": "2026-12-08", "mode": "reading"}, "web"))
    ok(services.log_bodyweight(them, {"lb": 180.4, "date": "2026-12-07", "mode": "reading"}, "web"))
    ok(services.log_bodyweight(them, {"kg": 80.9, "mode": "reading", "date": "2026-12-06",
                                      "occurred_at": "2026-12-06T07:15:00+00:00"}, "web"))
    ok(services.log_measurement(them, {"kind": "waist", "value": 84, "date": "2026-12-08"}, "web"))
    for ml in (500, 750):
        ok(services.log_measurement(them, {"kind": "water_ml", "value": ml, "mode": "increment",
                                           "date": "2026-12-08"}, "web"))
    assert context_activity.record_climb(them, on=date(2026, 12, 12), scale="V", grade="V4", attempts=3,
                                         completed=True, key="climb-key-round-trip", approved=True)["status"] == \
        "recorded"
    roti = ok(services.save_food(them, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120,
                                        "protein_g_per_serving": 3}, "web"))
    ok(services.log_food(them, {"date": "2026-12-09", "entries": [
        {"saved_food_id": roti.get("id") or roti["food"]["id"], "servings": 2, "meal": "dinner"}]}, "web"))
    logged = ok(services.log_food(them, {"date": "2026-12-10", "entries": [
        {"description": "Rice and dal", "kcal": 550, "meal": "lunch", "protein_g": 18, "carbs_g": 90, "fat_g": 12,
         "macros_estimated": False, "portion": "1 plate"},
        {"description": "Samosa", "kcal": 260, "meal": "snack", "estimated": True, "portion": "2 small"}]}, "web"))
    dal = next(e for e in logged["entries"] if e["description"] == "Rice and dal")
    ok(services.edit_entry(them, "food_entry", dal["id"], {"portion": "1 big plate", "revision": dal["revision"]},
                           "web"))
    ok(services.log_cardio(them, {"exercise": "Treadmill Walk", "minutes": 32.5, "distance_km": 3.2, "incline_pct": 6,
                                  "avg_hr": 128, "machine_kcal": 210, "notes": "Hill", "date": "2026-12-11"}, "web"))
    kept = staged(them, weigh("2026-12-10", 80.5), run("2026-12-11"), food("2026-12-12"), waist("2026-12-12", 82),
                  {"kind": "lift_session", "date": "2026-12-13", "sets": [
                      {"exercise": "Bench Press", "weight": 60, "reps": 8}]})
    ok(yes(them, kept))
    gone = staged(them, weigh("2026-12-14", 81), run("2026-12-14", 45))
    ok(yes(them, gone))
    ok(import_undo.confirm(them, gone, ok(import_undo.preview(them, gone))["code"], "web"))
    return them


def test_an_export_read_back_into_a_fresh_account_comes_back_whole_but_for_what_the_list_names(page, served,
                                                                                               make_user):
    """Exported, read back through the page into a fresh account, published, exported again: every column of every
    file of the two archives is compared (tests/round_trip.py), and only what its list names, each with why, may
    differ. The undone import's entries are deleted in the first, so they are left out on the device, and the record
    of imports is never replayed."""
    them = rich_account(make_user)
    first = ok(export.export_data(them))["files"]
    states = [r["state"] for r in table(first["import_batches.csv"]) if r["row"] == "batch"]
    assert states == ["published", "undone"]
    # the scenario reaches each kind of thing the list says is not restored yet
    assert len(table(first["measurement_events.csv"])) == 4 and table(first["fitness_revisions.csv"])
    assert table(first["context_climbs.csv"]) and "athlete_context.json" in first
    pick(page, "spotter-export.zip", zip_of(first), "application/zip")
    assert set(tags(page)) == {"Spotter: recognised"}
    assert {n: r["chosen"] for n, r in names_shown(page).items()} == {"Zorbo Sled Drive": OWN}
    send(page)
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    assert "Imported" in page.page.inner_text("main")
    second = ok(export.export_data(served.user_id))["files"]
    problems = round_trip.differences(first, second)
    assert problems == [], "\n".join(problems)
    assert len(table(second["food_entries.csv"])) == 4 and len(table(second["lift_sets.csv"])) == 5
    assert [r["state"] for r in table(second["import_batches.csv"]) if r["row"] == "batch"] == ["published"]


def test_the_round_trip_list_is_the_one_docs_rebirth_says():
    """Every file and column the comparison leaves out as not restored yet is named in docs/rebirth.md's round trip
    section, so the doc claims nothing that is not true."""
    from pathlib import Path
    doc = (Path(__file__).resolve().parents[2] / "docs" / "rebirth.md").read_text(encoding="utf-8")
    section = doc.split("### What a round trip does not bring back", 1)[1].split("\n## ", 1)[0]
    for name, (kind, _) in round_trip.FILES.items():
        assert name in section, name
    for (_, column), (kind, _) in round_trip.COLUMNS.items():
        assert column in section, column


# ---------------------------------------------------------------- rows all left out: the reason, not the mapping

DELETED_FILES = ("bodyweight.csv", "measurements.csv", "cardio_entries.csv", "food_entries.csv", "lift_sessions.csv")


def marked_deleted(files: dict, keep: str | None = None) -> tuple[dict, int]:
    """The export with deleted_at set on every row of its entry files, but the bodyweight row dated keep: the files,
    and the rows the page leaves out as deleted (each set of a deleted session counts, as the page counts it)."""
    out, gone = dict(files), 0
    for name in DELETED_FILES:
        text = files[name]
        rows = table(text)
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\r\n")
        writer.writeheader()
        for r in rows:
            if not (name == "bodyweight.csv" and r["date"] == keep):
                r["deleted_at"] = "2026-12-15T09:00:00+00:00"
                gone += name != "lift_sessions.csv"
            writer.writerow(r)
        out[name] = ("\ufeff" if text.startswith("\ufeff") else "") + buffer.getvalue()
    gone += len(table(files["lift_sets.csv"]))
    return out, gone


def an_export(make_user) -> dict:
    them = make_user(time_zone="UTC").id
    ok(yes(them, staged(them, weigh("2026-12-10", 80.5), weigh("2026-12-11", 80.1), run("2026-12-11"),
                        food("2026-12-12"), waist("2026-12-12", 82),
                        {"kind": "lift_session", "date": "2026-12-13", "sets": [
                            {"exercise": "Bench Press", "weight": 60, "reps": 8},
                            {"exercise": "Back Squat", "weight": 100, "reps": 5}]})))
    return ok(export.export_data(them))["files"]


def test_an_export_whose_every_row_is_deleted_says_so_with_the_count_and_never_blames_the_mapping(page, make_user):
    files, gone = marked_deleted(an_export(make_user))
    assert gone == 7  # 2 weigh-ins, 1 measurement, 1 cardio entry, 1 food entry, 2 sets
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    assert set(tags(page)) == {"Spotter: recognised"}
    page.page.click("#import-go")
    said = page.page.inner_text("#import-map-problem")
    assert said == f"Every row in this file is marked deleted, so there is nothing to import: {gone} rows are left out."
    assert page.page.is_hidden("#import-problem")  # said beside the button, once
    assert "mapping" not in said and page.posts == []


def test_one_live_row_among_deleted_ones_imports_and_the_deleted_are_counted_as_left_out(page, served, make_user):
    files, gone = marked_deleted(an_export(make_user), keep="2026-12-11")
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    send(page)
    assert [(r["kind"], r["date"], r["weight"]) for r in staged_rows(served.user_id)] == [
        ("bodyweight", "2026-12-11", "80.1")]
    left = {x["reason"]: x["rows"] for x in rows_field(page.posts[-1])["left_out"]}
    assert left["Deleted in Spotter"] == gone
    assert f"Deleted in Spotter: {gone}" in page.page.inner_text("main")


def test_rows_left_out_for_more_than_one_stated_reason_are_named_with_their_counts(page):
    """Hevy's warm-up sets, left out by the page's choice, and every other set's exercise left out by the person: no
    row is left, and the page names both reasons with their counts, not the mapping."""
    rows = table((FIXTURES / "hevy_workouts.csv").read_text(encoding="utf-8"))
    warm = sum("warm" in r["set_type"].lower() for r in rows)
    assert 0 < warm < len(rows)
    pick_file(page, FIXTURES / "hevy_workouts.csv")
    for name in names_shown(page):
        page.page.get_by_label(name, exact=True).select_option("-")
    page.page.click("#import-go")
    said = page.page.inner_text("#import-map-problem")
    assert said.startswith("Every row in this file was left out, so there is nothing to import. ")
    assert f"Warm-up sets: {rows_said(warm)}." in said
    assert f"Rows of an exercise you left out: {rows_said(len(rows) - warm)}." in said and "mapping" not in said


def rows_said(n: int) -> str:
    return f"{n:,} {'row' if n == 1 else 'rows'}"
    assert page.posts == []


# ---------------------------------------------------------------- an unrecognised file's shape, and no model button

def test_an_unrecognised_file_sends_its_shape_with_no_value_and_the_page_has_no_model_button(page, served):
    pick_file(page, FIXTURES / "weights.json")
    assert tags(page) == ["Not recognised: say what each column is"]
    buttons = [b.strip() for b in page.page.locator("#import-map button").all_inner_texts()]
    assert buttons == ["Preview the import"]
    send(page)
    shapes = rows_field(page.posts[-1])["shapes"]
    assert [(x["file_kind"], x["headers"], x["kind"]) for x in shapes] == [("json", ["day", "weight_lb", "note"], "body")]
    text = json.dumps(shapes)
    assert "176.4" not in text and "unmapped private note" not in text and "weights.json" not in text
    with db.new_session() as s:
        seen = s.scalars(select(import_store.ShapeSeen).where(import_store.ShapeSeen.user_id == served.user_id)).all()
    assert [(x.fingerprint, x.times) for x in seen] == [(import_shapes.fingerprint("json", ["day", "weight_lb", "note"]), 1)]


def test_pasted_rows_and_a_recognised_file_send_no_shape(page, served):
    page.page.fill("#pasted", "date\tweight_kg\n2026-12-13\t80.1\n")
    page.page.click("#import-paste button[value=paste]")
    page.page.wait_for_selector("#import-map:not([hidden])")
    send(page)
    assert "shapes" not in rows_field(page.posts[-1])
    page.page.goto(f"{served.base_url}/settings/import")
    pick_file(page, FIXTURES / "hevy_measurements.csv")
    send(page)
    assert "shapes" not in rows_field(page.posts[-1])
    with db.new_session() as s:
        assert s.scalars(select(import_store.ShapeSeen)).all() == []
