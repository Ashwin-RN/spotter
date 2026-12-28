"""Notes on every entry, T11, in Chromium: another app's comment column stays on the device until the person picks it,
and then goes with the weigh-in, the body size or the food it is of; a note the page made is cut to 2,000 characters
and counted, one cell sent as it stands never is; and Spotter's own export brings back the note of every entry, a day of
water's on the day's one entry. What is staged and written is read back from the test database."""

import csv
import io
import json

import pytest

from app import db, measure_store, services
from app.services import export
from tests.test_notes_entries import NOTE, OTHER, eat, log_waist, log_water, log_weight
from tests.test_notes_export import TEXTS
from tests.test_notes_import import MODELS, notes_of

from .test_import_own import rows_field
from .test_import_p5 import table, zip_of
from .test_import_page import no_file_in_any_post, ok, pick, send, staged_rows, tags

SEES = "Your assistant sees a note with its entry."
CUT = "past 2,000 characters of notes with the columns kept as notes or a day's notes joined"
BODY = "date,weight_kg,waist_cm,comment\n2026-12-10,80.1,84,slept badly\n2026-12-11,80.2,,\n"
FOOD = "date,meal,food,calories,comment\n2026-12-10,lunch,Rice,500,too salty\n2026-12-10,lunch,Dal,200,\n"


def field(page, column: str):
    return page.page.locator(".map-columns").get_by_label(column, exact=True)


def chosen(page, column: str) -> str:
    return field(page, column).input_value()


def text(page) -> str:
    return page.page.inner_text("#import-map")


@pytest.mark.parametrize("file, note", [(BODY, "slept badly"), (FOOD, "too salty")], ids=["weigh-ins", "food"])
def test_a_comment_column_starts_on_leave_out_and_stays_on_the_device(page, served, file, note):
    pick(page, "history.csv", file.encode())
    assert chosen(page, "comment") == "skip" and SEES not in text(page)
    offered = field(page, "comment").locator("option").evaluate_all("options => options.map(o => o.value)")
    assert "keep_note" in offered and "notes" not in offered
    send(page)
    no_file_in_any_post(page, note)
    assert all("notes" not in x for r in staged_rows(served.user_id) for x in (r, *r.get("entries", [])))


def test_a_comment_kept_as_a_note_goes_on_the_first_entry_of_its_line_only(page, served):
    pick(page, "history.csv", BODY.encode())
    field(page, "comment").select_option("keep_note")
    assert SEES in text(page)
    send(page)
    assert [(r["kind"], r["date"], r.get("notes")) for r in staged_rows(served.user_id)] == [
        ("bodyweight", "2026-12-10", "comment: slept badly"), ("measurement", "2026-12-10", None),
        ("bodyweight", "2026-12-11", None)]
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    assert notes_of(served.user_id, "bodyweight") == ["comment: slept badly", ""]
    assert notes_of(served.user_id, "measurement") == [""]


def test_a_comment_kept_as_a_note_goes_on_its_own_food(page, served):
    pick(page, "history.csv", FOOD.encode())
    field(page, "comment").select_option("keep_note")
    send(page)
    [row] = staged_rows(served.user_id)
    assert "notes" not in row and [(e["description"], e.get("notes")) for e in row["entries"]] == [
        ("Rice", "comment: too salty"), ("Dal", None)]
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    assert notes_of(served.user_id, "food_entry") == ["comment: too salty", ""]


@pytest.mark.parametrize("over", [0, 1, 300])
def test_a_kept_food_column_is_cut_past_2000_characters_and_each_food_is_counted(page, served, over):
    long = "x" * (2000 - len("comment: ") + over)  # with its label: 2,000 characters and over
    lines = ["date,meal,food,calories,comment", f"2026-12-10,lunch,Rice,500,{long}", f"2026-12-10,lunch,Dal,200,{long}",
             "2026-12-10,dinner,Soup,150,short"]
    pick(page, "history.csv", ("\n".join(lines) + "\n").encode())
    field(page, "comment").select_option("keep_note")
    said = f"2 entries run {CUT}: {2 * over} characters are cut from the end."
    assert (said in text(page)) == bool(over), text(page)[-1500:]
    send(page)
    [row] = staged_rows(served.user_id)
    assert [len(e["notes"]) for e in row["entries"]] == [2000, 2000, len("comment: short")]
    cut = rows_field(page.posts[-1]).get("notes_cut")
    assert cut == ({"entries": 2, "characters": 2 * over} if over else None)
    shown = page.page.inner_text("main")
    assert (f"2 entries ran {CUT}: {2 * over} characters were cut from the end." in shown) == bool(over)


# ---------------------------------------------------------------- Spotter's own export, read back

def exported(uid) -> dict:
    return ok(export.export_data(uid))["files"]


UNIT = {"water_ml": "ml", "steps": "steps"}


def events(*rows) -> str:
    """A measurement_events.csv as the export writes it: (id, kind, value, note, a time, deleted) each."""
    out = io.StringIO(newline="")
    header = [c.name for c in measure_store.events.c if c.name not in export.LEFT_OUT]
    assert header[-1] == "notes"
    writer = csv.DictWriter(out, header, restval="")
    writer.writeheader()
    for number, kind, value, note, at, deleted in rows:
        writer.writerow({"id": number, "date": "2026-12-08", "kind": kind, "mode": "increment", "value": value,
                         "unit": UNIT[kind], "original_value": value, "original_unit": UNIT[kind], "occurred_at": at,
                         "zone": "UTC", "logged_by": "web", "revision": 1, "notes": note, "deleted_at": deleted})
    return "\ufeff" + out.getvalue()


def days(*rows) -> str:
    lines = ["id,date,kind,value,unit,logged_by,created_at,updated_at,deleted_at"]
    lines += [f"{number},2026-12-08,{kind},{value},{UNIT[kind]},web,,," for number, kind, value in rows]
    return "\ufeff" + "\r\n".join(lines) + "\r\n"


def pick_zip(page, files: dict):
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")


def left_reasons(page) -> set:
    return {x["reason"] for x in rows_field(page.posts[-1])["left_out"]}


def section(page, name: str) -> str:
    return page.page.locator(".map-file").filter(has_text=name).first.inner_text()


@pytest.mark.parametrize("note", TEXTS, ids=lambda t: ascii(t[:12]))
def test_an_export_read_back_gives_every_entry_its_note_as_it_was_written(page, served, make_user, note):
    them = make_user(time_zone="UTC").id
    ok(log_weight(them, notes=note))
    ok(log_waist(them, notes=note))
    ok(eat(them, {"description": "Rice", "kcal": 500, "meal": "lunch", "notes": note},
           {"description": "Dal", "kcal": 200, "meal": "lunch"}))
    ok(services.log_lifts(them, {"new_session": True, "notes": note, "sets": [
        {"exercise": "Back Squat", "exact": True, "weight_kg": 100, "reps": 5}]}, "web"))
    ok(services.log_cardio(them, {"exercise": "Treadmill Walk", "minutes": 30, "notes": note}, "web"))
    pick_zip(page, exported(them))
    assert set(tags(page)) == {"Spotter: recognised"} and SEES in text(page)
    assert "Used with measurements.csv: the notes of a day go back with it." in section(page, "measurement_events.csv")
    send(page)
    assert not any("measurement" in r for r in left_reasons(page))
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    for kind in MODELS:
        assert notes_of(served.user_id, kind) == notes_of(them, kind), kind
    assert note in notes_of(served.user_id, "measurement")
    first, second = exported(them), exported(served.user_id)
    for name in ("bodyweight.csv", "measurement_events.csv", "food_entries.csv"):
        assert [r["notes"] for r in table(second[name])] == [r["notes"] for r in table(first[name])], name


def test_a_day_of_water_comes_back_as_one_entry_with_its_notes_in_the_days_order(page, served):
    """Ids 2, 9 and 10, written out of order: 10 comes after 2 only when an id is read as a number. A deleted event
    brings nothing, and another kind's note stays its own."""
    pick_zip(page, {"measurements.csv": days((10, "water_ml", 1050), (11, "steps", 4000)), "measurement_events.csv": events(
        (10, "water_ml", 300, OTHER, "", ""), (9, "water_ml", 500, "", "", ""), (2, "water_ml", 250, NOTE, "", ""),
        (12, "water_ml", 90, "gone", "", "2026-12-09T08:00:00+00:00"), (11, "steps", 4000, "a walk", "", ""))})
    send(page)
    assert [(r["measurement_kind"], r["value"], r["notes"]) for r in staged_rows(served.user_id)] == [
        ("water_ml", "1050", f"{NOTE}\n{OTHER}"), ("steps", "4000", "a walk")]
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    assert notes_of(served.user_id, "measurement") == [f"{NOTE}\n{OTHER}", "a walk"]


def test_the_days_order_is_known_times_first_then_the_ids_as_numbers(page, served):
    pick_zip(page, {"measurements.csv": days((10, "water_ml", 5)), "measurement_events.csv": events(
        (2, "water_ml", 1, "third", "", ""), (10, "water_ml", 1, "fifth", "", ""), (9, "water_ml", 1, "fourth", "", ""),
        (3, "water_ml", 1, "second", "2026-12-08T10:00:00+00:00", ""),
        (4, "water_ml", 1, "first", "2026-12-08T09:30:00+00:00", ""))})
    send(page)
    [row] = staged_rows(served.user_id)
    assert row["notes"].split("\n") == ["first", "second", "third", "fourth", "fifth"]


def test_the_order_is_the_one_the_day_itself_gives_its_notes_in(page, served, make_user):
    """The page's join and measure_store.Day.notes, on a day of 12 parts, some with a time."""
    them = make_user(time_zone="UTC").id
    for k in range(12):
        ok(log_water(them, 100 + k, date="2026-12-08", notes=f"part {k}", **(
            {"occurred_at": f"2026-12-08T{20 - k:02}:00:00+00:00"} if k % 4 == 0 else {})))
    with db.new_session() as s:
        [day] = measure_store.days(s, them)
        kept = day.notes
    assert kept.split("\n")[:3] == ["part 8", "part 4", "part 0"]
    pick_zip(page, exported(them))
    send(page)
    [row] = staged_rows(served.user_id)
    assert row["notes"] == kept


def test_a_days_notes_joined_past_2000_characters_are_cut_and_counted_with_no_column_kept(page, served):
    pick_zip(page, {"measurements.csv": days((2, "water_ml", 500)), "measurement_events.csv": events(
        (1, "water_ml", 250, "a" * 1500, "", ""), (2, "water_ml", 250, "b" * 1500, "", ""))})
    assert f"1 entry runs {CUT}: 1,001 characters are cut from the end." in text(page)
    send(page)
    [row] = staged_rows(served.user_id)
    assert row["notes"] == "a" * 1500 + "\n" + "b" * 499
    assert rows_field(page.posts[-1])["notes_cut"] == {"entries": 1, "characters": 1001}
    assert f"1 entry ran {CUT}: 1,001 characters were cut from the end." in page.page.inner_text("main")


def test_one_cell_past_2000_characters_on_notes_is_sent_whole_and_refused_by_spotter(page, served):
    long = "x" * 2001
    pick_zip(page, {
        "bodyweight.csv": f"id,date,kg,logged_by,created_at,updated_at,deleted_at,notes\r\n1,2026-12-10,80,web,,,,{long}\r\n"
                          "2,2026-12-11,81,web,,,,fine\r\n",
        "measurements.csv": days((2, "water_ml", 250)),
        "measurement_events.csv": events((2, "water_ml", 250, long, "", ""))})
    assert "cut from the end" not in text(page)
    send(page)
    assert [len(r["notes"]) for r in staged_rows(served.user_id)] == [2001, 4, 2001]
    assert "notes_cut" not in rows_field(page.posts[-1])
    assert "notes is 2001 characters, and the most is 2000." in page.page.inner_text("main")
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    assert notes_of(served.user_id, "bodyweight") == ["fine"] and notes_of(served.user_id, "measurement") == []


def test_the_events_file_alone_or_in_another_folder_is_named_as_left_out(page, served):
    body = "\ufeffid,date,kg,logged_by,created_at,updated_at,deleted_at,notes\r\n1,2026-12-10,80,web,,,,\r\n"
    noted = events((2, "water_ml", 250, NOTE, "", ""))
    pick_zip(page, {"bodyweight.csv": body, "measurement_events.csv": noted})
    assert "Left out: Each measurement as it was logged" in section(page, "measurement_events.csv")
    send(page)
    alone = [r for r in left_reasons(page) if r.startswith("Each measurement as it was logged")]
    assert alone and NOTE.encode() not in page.posts[-1]
    page.page.goto(f"{served.base_url}/settings/import")
    pick_zip(page, {"a/bodyweight.csv": body, "a/measurements.csv": days((2, "water_ml", 250)),
                    "b/measurement_events.csv": noted})
    send(page)
    assert set(alone) <= left_reasons(page) and NOTE.encode() not in page.posts[-1]


def without_notes(text: str) -> str:
    """A file as an export before notes were kept wrote it: the same rows, no notes column."""
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"), newline="")))
    at = rows[0].index("notes")
    out = io.StringIO(newline="")
    csv.writer(out).writerows([r[:at] + r[at + 1:] for r in rows])
    return "\ufeff" + out.getvalue()


def test_an_older_export_reads_as_before(page, served, make_user):
    them = make_user(time_zone="UTC").id
    ok(log_weight(them))
    ok(log_waist(them))
    ok(eat(them, {"description": "Rice", "kcal": 500, "meal": "lunch"}))
    files = exported(them)
    for name in ("bodyweight.csv", "food_entries.csv", "measurement_events.csv", "climb_metadata.csv"):
        files[name] = without_notes(files[name])
    pick_zip(page, files)
    assert set(tags(page)) == {"Spotter: recognised"} and SEES not in section(page, "bodyweight.csv")
    assert "Left out: Spotter's own record beside each entry" in section(page, "measurement_events.csv")
    send(page)
    rows = staged_rows(served.user_id)
    assert sorted(r["kind"] for r in rows) == ["bodyweight", "food_entry", "measurement"]
    assert "notes" not in json.dumps(rows)


def test_an_export_already_read_in_is_already_there_with_its_notes(page, served, make_user):
    them = make_user(time_zone="UTC").id
    ok(log_weight(them, notes=NOTE))
    for ml, note in ((250, NOTE), (300, OTHER)):
        ok(log_water(them, ml, notes=note))
    files = exported(them)
    for again in (False, True):
        page.page.goto(f"{served.base_url}/settings/import")
        pick_zip(page, files)
        send(page)
        said = page.page.inner_text("main")
        assert ("Would write nothing." in said) == again and "not added" not in said
        if not again:
            with page.page.expect_navigation():
                page.page.click("button[value=confirm]")
    assert notes_of(served.user_id, "measurement") == [f"{NOTE}\n{OTHER}"]
