"""Stage 9 review probes, the import page in Chromium: each test answers one finding of the two outside reviews of the
import page (Astra's, in the order its file lists them, PA1 to PA24; Neon's numbered ones, PN1 to PN15; the ids are in
each docstring, with the finding both reviewers share named once). A probe passes when the page does what the reviewer
says a person should get, and fails when the fault is real. A probe whose right answer is the owner's product choice
records what happens (lines starting RECORD, shown with -rP) and asserts only what is not in question. Every input is
made here from synthetic data, or exported from a synthetic account. The clock is frozen at 2026-12-17 (NOW).

A probe of a tab that freezes or runs out of memory gives the page a few seconds and reads a timeout as the fault. This
module's Chromium runs with a smaller script heap, so a page that allocates without end stops soon and never takes the
machine's memory with it."""

import csv
import io
import json
import zipfile
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from app import db, import_store, services
from app.services import exercises_own, export, import_file

from .test_import_own import names_of, own_of, rows_field
from .test_import_page import (CSV, FIXTURES, lying, names_shown, ok, pick, pick_file, send, staged_rows, tags,
                               zipped)
from .test_stage9_probes import an_export, hevy, shown_problem, zip_of
from .test_stage9_round_trip import cardio_rows

SLED = "Zorbo Sled Drive"
KM = {"km": 1.0, "mi": 1.609344, "m": 0.001}
CM = {"cm": 1.0, "in": 2.54}
KG = {"kg": 1.0, "lb": 0.45359237}


@pytest.fixture(scope="module")
def chromium():
    """As tests/browser/conftest.py's, with the page's script heap held to 512 MB: a page that allocates without end
    (PA1, PN9) stops in seconds."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("Playwright is not installed on this machine")
    runner = sync_playwright().start()
    try:
        browser = runner.chromium.launch(args=["--js-flags=--max-old-space-size=512"])
    except Exception as e:  # noqa: BLE001 - any launch failure means no usable Chromium here
        runner.stop()
        pytest.skip(f"Playwright's Chromium is not installed or will not start: {str(e).splitlines()[0][:160]}")
    yield browser
    browser.close()
    runner.stop()


# ---------------------------------------------------------------- helpers

SETTLED = ("() => location.search.includes('batch=') || !document.getElementById('import-map-problem') || "
           "!document.getElementById('import-map-problem').hidden || !!document.querySelector('#import-ranges button')")


def go(w, timeout=60_000) -> int | None:
    """Preview pressed: the batch the server staged, or None when the page (or the server) said why not."""
    p = w.page
    p.click("#import-go")
    p.wait_for_function(SETTLED, timeout=timeout)
    p.wait_for_load_state("load")
    return int(p.url.split("batch=")[1].split("&")[0]) if "batch=" in p.url else None


def said(w) -> str:
    """What the page says is wrong now: beside Preview, above the file, or the server's refusal."""
    p = w.page
    for sel in ("#import-map-problem", "#import-problem", "main p.error"):
        if p.locator(sel).count() and p.is_visible(sel):
            return p.inner_text(sel)
    return ""


def bodies(w) -> list[dict]:
    """Each rows field the page posted, in order."""
    return [rows_field(b) for b in w.posts if b'name="rows"' in b]


def unit(body: dict, row: dict, kind: str, item: dict | None = None) -> str | None:
    """The unit a number is sent in: the send's, then its row's, then its set's own."""
    return {**body.get("units", {}), **(row.get("units") or {}), **((item or {}).get("units") or {})}.get(kind)


def publish(w) -> bool:
    """The preview's yes pressed when it offers one: True when it imported."""
    p = w.page
    if p.locator("button[value=confirm]").count() == 0:
        return False
    with p.expect_navigation():
        p.click("button[value=confirm]")
    return "Imported" in p.inner_text("main")


def file_index(w, name: str) -> int:
    heads = w.page.locator(".map-file h3").all_inner_texts()
    return next(k for k, h in enumerate(heads) if h.startswith(name))


def column_of(w, index: int, label: str) -> int:
    labels = w.page.locator(f".map-file[data-file='{index}'] .map-columns th label").all_inner_texts()
    return labels.index(label)


def batches(uid: int) -> int:
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(import_store.Batch).where(import_store.Batch.user_id == uid))


def windows_paths(files: dict[str, bytes]) -> bytes:
    """A zip whose names hold a backslash, as Windows' Compress-Archive writes them. Python's zipfile turns a
    backslash into / on Windows, so each name is written with | and the bytes put right after (same length)."""
    return zipped(files).replace(b"export|", b"export\\")


def rewritten(text: str, **changes) -> str:
    """An exported CSV's every row with these columns changed, its header and BOM as they were."""
    header = next(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=header, lineterminator="\r\n")
    w.writeheader()
    for r in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        w.writerow({**r, **changes})
    return ("\ufeff" if text.startswith("\ufeff") else "") + out.getvalue()


def form_fields(w, action: str) -> tuple[dict, list]:
    """The first form on the page whose action is this one: its hidden fields, and its buttons' (name, value)."""
    return w.page.evaluate("""action => {
        for (const f of document.querySelectorAll('form')) {
            const hidden = {}, buttons = [];
            for (const e of f.elements) {
                if (e.type === 'hidden' && e.name) hidden[e.name] = e.value;
                else if (e.tagName === 'BUTTON' && e.name) buttons.push([e.name, e.value]);
            }
            if (hidden.action === action || buttons.some(b => b[0] === 'action' && b[1] === action)) return [hidden, buttons];
        }
        return [null, []];
    }""", action)


def post_form(w, fields: dict):
    return w.page.request.post(f"{w.base_url}/settings/import", form=fields)


# ---------------------------------------------------------------- the tab, and bounds

def test_PA1_a_sets_column_of_a_huge_number_never_hangs_the_tab(page, served):
    """PA1 (Astra MUST FIX 14): sets 1000000000000000000. Past 2^53 a subtraction of 20 leaves the number as it was,
    so the expansion loop never ends. The page must answer within seconds: a map, or a refusal."""
    p = page.page
    p.set_input_files("#import-pick", files=[{"name": "log.csv", "mimeType": "text/csv", "buffer":
                                              b"date,ex,sets,reps,wt\n2026-12-10,Back Squat,1000000000000000000,5,100kg\n"}])
    try:
        p.wait_for_selector("#import-map:not([hidden]), #import-problem:not([hidden])", timeout=5_000)
        answered = ""
    except Exception as e:  # noqa: BLE001 - a timeout or a crashed tab is the fault this probe looks for
        answered = str(e).splitlines()[0][:200]
    assert not answered, f"the page did not answer within 5 s of the pick (the set expansion runs on): {answered}"
    if p.is_visible("#import-map"):
        go(page, timeout=5_000)
        sent = sum(x.get("times", 1) for b in bodies(page) for r in b["rows"] for x in r.get("sets", []))
        assert sent <= 10_000, f"a send held {sent} sets"


def test_PN9_more_than_300_exercise_names_are_bounded_before_the_names_step_is_drawn(page, served):
    """PN9 (Neon 9): LIMITS.names (300) is checked only at Preview; the names step draws a select for every name
    first. With 301 distinct unknown names (the smallest file past the bound), the page answers within 10 s and draws
    no more than 300 names."""
    lines = ["date,exercise,weight_kg,reps"] + [f"2026-12-10,Zorbo Quux Movement Number {k:03d} Variant,60,5"
                                                for k in range(301)]
    p = page.page
    p.set_input_files("#import-pick", files=[{"name": "many.csv", "mimeType": "text/csv",
                                              "buffer": ("\n".join(lines) + "\n").encode()}])
    p.wait_for_selector("#import-map:not([hidden]), #import-problem:not([hidden])", timeout=10_000)
    drawn = p.locator("#import-names-step tbody tr:not([data-alias])").count()
    assert drawn <= 300, f"the names step drew {drawn} names, past the page's bound of 300, before any limit was said"


# ---------------------------------------------------------------- what leaves the device

@pytest.mark.parametrize("data, remember, secrets", [
    (b",80kg,PRIVATE-A\n2026-01-02,81kg,PRIVATE-B\n", False, ["PRIVATE-A", "80kg"]),
    (b",80.5 kg,Private note\n2026-12-10,80.2 kg,\n", True, ["Private note", "80.5 kg"]),
], ids=["astra remember off", "neon remember on"])
def test_PA2_PN11_a_first_row_of_values_is_never_sent_as_column_names(page, served, data, remember, secrets):
    """PA2 (Astra MUST FIX 11), PN11 (Neon 11, its second case): a file with no header row whose first line has no
    recognisable date or plain number (a blank, a unit beside the number). That line is read as column names, and
    shapes and mappings carry its values though the person left the third column out."""
    pick(page, "weights.csv", data)
    p = page.page
    p.select_option("#kind-0", "body")
    p.select_option("#field-0-0", "date")
    p.select_option("#field-0-1", "weight")
    p.select_option("#field-0-2", "skip")
    if not remember:
        p.uncheck("#remember-0")
    if p.input_value("#unit-weight_unit") == "":
        p.select_option("#unit-weight_unit", "kg")
    go(page)
    assert bodies(page), f"nothing was sent: {said(page)!r}"
    kept = json.dumps({"shapes": bodies(page)[-1].get("shapes", []), "mappings": bodies(page)[-1].get("mappings", [])})
    leaked = [x for x in secrets if x in kept]
    assert not leaked, f"values of the file left as column names: {leaked} in {kept}"


def test_PN11_a_file_whose_every_column_is_left_out_saves_no_mapping(page, served):
    """PN11 (Neon 11, its first case): in a zip, medical.csv's every column is set to Leave out. It sends no row, and
    a file left unmapped saves no mapping (the owner's ruling, 2026-12-20): its headers never leave."""
    pick(page, "export.zip", zipped({"weights.csv": b"date,weight_kg\n2026-12-10,80\n",
                                     "medical.csv": b"Date,Weight,Private Diagnosis\n2026-12-10,,secret\n"}),
         "application/zip")
    k = file_index(page, "medical.csv")
    for col in range(3):
        page.page.select_option(f"#field-{k}-{col}", "skip")
    send(page)
    body = bodies(page)[-1]
    headers = [x["headers"] for x in body.get("mappings", []) + body.get("shapes", [])]
    assert not [h for h in headers if "Private Diagnosis" in h], f"sent with the rows: {headers}"


def test_PA3_a_column_shown_as_leave_out_is_never_sent(page, served):
    """PA3 (Astra MUST FIX 12): in a Spotter export, lift_sets.csv's session_id column is shown as Leave out, yet the
    send carries lift_session:11. What is shown and what is sent must agree."""
    files = {x.name: x.read_bytes() for x in sorted((FIXTURES / "spotter").iterdir())}
    pick(page, "spotter-export.zip", zipped(files), "application/zip")
    k = file_index(page, "lift_sets.csv")
    shown = page.page.input_value(f"#field-{k}-{column_of(page, k, 'session_id')}")
    send(page)
    ids = [r.get("source", {}).get("id") for r in bodies(page)[-1]["rows"] if r["kind"] == "lift_session"]
    assert not (shown == "skip" and "lift_session:11" in ids), (
        f"session_id is shown as {shown!r} (Leave out), and the send carries {ids}")


def test_PA15_a_file_shown_as_left_out_supplies_no_value(page, served, make_user):
    """PA15 (Astra MUST FIX 13): a weigh-in logged as 176.4 lb, exported. weight_metadata.csv is shown as "Left out",
    yet its 176.4 and lb are sent in place of bodyweight.csv's kg. The page must show that file as used (with a way to
    leave it out), or send nothing of it."""
    them = make_user(time_zone="UTC").id
    ok(services.log_bodyweight(them, {"lb": 176.4, "mode": "reading", "date": "2026-12-10"}, "web"))
    files = ok(export.export_data(them))["files"]
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    k = file_index(page, "weight_metadata.csv")
    section = page.page.inner_text(f".map-file[data-file='{k}']")
    send(page)
    body = bodies(page)[-1]
    weighed = [(r["weight"], unit(body, r, "weight_unit")) for r in body["rows"] if r["kind"] == "bodyweight"]
    shown_out = "Left out" in section
    assert not (shown_out and weighed == [("176.4", "lb")]), (
        f"weight_metadata.csv is shown as {section.splitlines()[-1]!r}, and the weigh-in is sent as {weighed} from it")


# ---------------------------------------------------------------- units

def test_PA4_two_body_sizes_in_two_units_keep_each_its_own(page, served):
    """PA4 (Astra MUST FIX 3): Waist (cm) and Hips (in). The first header's unit is used for both, so hips 40 in is
    sent as 40 cm. Hips must reach Spotter as 101.6 cm, or the page asks about the two units."""
    pick(page, "sizes.csv", b"Date,Waist (cm),Hips (in)\n2026-01-02,90,40\n")
    batch = go(page)
    if batch is None:
        assert "unit" in said(page).lower() or "in" in said(page), f"refused for another reason: {said(page)!r}"
        return
    body = bodies(page)[-1]
    hips = [float(r["value"]) * CM[unit(body, r, "length_unit")] for r in body["rows"]
            if r.get("measurement_kind") == "hips"]
    assert hips and abs(hips[0] - 101.6) < 0.01, f"hips 40 in was sent as {hips} cm (units {body['units']})"


def test_PA19_a_column_mapped_as_the_unit_of_each_row_is_read_for_the_weight(page, served):
    """PA19 (Astra MUST FIX 4): date,weight,unit with 80 kg and 176 lb. The person maps unit to "Unit (per row)" and
    chooses kg for the file. The 176 row must go as lb, or the page refuses the mapping."""
    pick(page, "w.csv", b"date,weight,unit\n2026-01-01,80,kg\n2026-01-02,176,lb\n")
    page.page.select_option("#field-0-2", "unit")
    page.page.select_option("#unit-weight_unit", "kg")
    batch = go(page)
    if batch is None:
        assert said(page), "nothing was sent and nothing was said"
        return
    body = bodies(page)[-1]
    rows = {r["date"]: (r["weight"], unit(body, r, "weight_unit")) for r in body["rows"] if r["kind"] == "bodyweight"}
    assert rows.get("2026-01-02") == ("176", "lb"), f"the rows were sent as {rows}: the row's own unit was not read"


def test_PA5_a_bodyweight_lift_with_no_weight_column_previews(page, served):
    """PA5 (Astra MUST FIX 19): Date,Exercise,Reps with Pull-Up 8. The page makes a 0 weight, then asks for the unit of
    the weights, with no control to choose it. The set must preview at 0 kg."""
    pick(page, "pullups.csv", b"Date,Exercise,Reps\n2026-01-02,Pull-Up,8\n")
    control = page.page.locator("#unit-weight_unit").count()
    batch = go(page)
    assert batch is not None, f"refused before sending: {said(page)!r}; a weight unit control on the page: {control}"
    sets = [x for r in staged_rows(served.user_id) if r["kind"] == "lift_session" for x in r["sets"]]
    assert sets == [{"exercise": "Pull-Up", "weight": "0", "reps": "8"}], sets


def test_PA6_kilojoules_are_never_sent_as_calories(page, served):
    """PA6 (Astra MUST FIX 2): Energy (kJ) 1255. The guess maps it to kcal and 1,255 kcal is sent. It must be left
    unmapped (or converted), never sent as kcal as written."""
    pick(page, "food.csv", b"Date,Meal,Food,Energy (kJ)\n2026-01-02,Lunch,Rice,1255\n")
    field = page.page.input_value("#field-0-3")
    go(page)
    kcal = [e["kcal"] for b in bodies(page) for r in b["rows"] for e in r.get("entries", [])]
    assert "1255" not in kcal, f"Energy (kJ) was mapped to {field!r} and sent as kcal: {kcal}"


def test_PA12_a_time_in_seconds_written_with_a_plus_is_not_read_as_minutes(page, served):
    """PA12 (Astra MUST FIX 1): Duration (s) +120. The page fails to read the plus, sends the text in minutes, and
    Spotter stores 120 minutes. It must be 2 minutes, or refused in words."""
    pick(page, "runs.csv", b"Date,Activity,Duration (s)\n2026-01-02,Outdoor Run,+120\n")
    batch = go(page)
    if batch is not None:
        publish(page)
    stored = [float(r["minutes"]) for r in cardio_rows(served.user_id)]
    assert 120.0 not in stored, f"+120 seconds was stored as {stored} minutes"


def test_PN1_a_time_of_day_column_is_not_taken_as_the_duration(page, served):
    """PN1 (Neon 1): Date,Time,Activity,Distance (km),Duration with 07:30 and 30. Time is read as a clock duration
    (7.5 minutes) and Duration is left out unasked. No run may be sent as 7.5 or 8.25 minutes."""
    pick(page, "runs.csv", b"Date,Time,Activity,Distance (km),Duration\n2026-12-10,07:30,Outdoor Run,5.0,30\n"
                           b"2026-12-11,08:15,Outdoor Run,6.0,35\n")
    fields = [page.page.input_value(f"#field-0-{c}") for c in range(5)]
    go(page)
    minutes = [float(r["minutes"]) for b in bodies(page) for r in b["rows"] if r["kind"] == "cardio_entry"]
    assert not {7.5, 8.25} & set(minutes), f"fields guessed {fields}; the runs were sent as {minutes} minutes"


@pytest.mark.parametrize("data, maps, name", [
    (b"Date,Activity,Duration (s),Distance (m),Avg Speed\n2026-12-10,Outdoor Run,1800,5000,10\n", {}, "A"),
    (b"Date,Activity,Duration (s),Speed (km/h),Distance (m)\n2026-12-10,Outdoor Walk,1800,,250\n",
     {3: "speed", 4: "distance"}, "B"),
    (b"Date,Activity,Duration (s),Distance (km),Distance (m)\n2026-12-10,Outdoor Walk,1800,,250\n",
     {3: "skip", 4: "distance"}, "B remapped"),
], ids=["A speed beside metres", "B speed in km/h beside metres", "B a km column left out for a metres one"])
def test_PN2_a_distance_in_metres_and_a_speed_each_keep_their_own_unit(page, served, data, maps, name):
    """PN2 (Neon 2): one distance unit holds for distance and speed. (A) Distance (m) makes a speed of 10 into
    0.01 km/h. (B) a km/h speed column, or a km column left out, makes 250 m into 250 km, and m cannot be chosen."""
    pick(page, "cardio.csv", data)
    for col, field in maps.items():
        page.page.select_option(f"#field-0-{col}", field)
    offered = page.page.locator("#unit-distance_unit option").evaluate_all("o => o.map(x => x.value)")
    batch = go(page)
    if batch is None:
        assert said(page), "nothing was sent and nothing was said"
        return
    body = bodies(page)[-1]
    [row] = [r for r in body["rows"] if r["kind"] == "cardio_entry"]
    km = float(row["distance"]) * KM[unit(body, row, "distance_unit")] if row.get("distance") else None
    speed = float(row["speed"]) * KM[unit(body, row, "distance_unit")] if row.get("speed") else None
    want = 5.0 if name == "A" else 0.25
    assert km is not None and abs(km - want) < 1e-9 and (speed is None or speed >= 1), (
        f"sent distance {km} km (the file says {want} km), speed {speed} km/h; units offered {offered}")


@pytest.mark.parametrize("header", ["Waist (measured in morning)", "Waist in mm"])
def test_PN3_the_word_in_inside_a_header_is_not_read_as_inches(page, served, header):
    """PN3 (Neon 3): "in" as a word in a body size's header fills the unit with inches, so 84 cm goes as 84 in."""
    pick(page, "waist.csv", f"Date,{header}\n2026-12-10,84\n".encode())
    filled = page.page.input_value("#unit-length_unit")
    assert filled != "in", f"{header!r} filled the body size unit with {filled!r}"


# ---------------------------------------------------------------- dates

@pytest.mark.parametrize("data", [
    b"date,weight_kg\n04/05/25,80\n05/06/25,81\n06/07/2025,82\n",
    b"date,weight_kg\n02/03/2026,80.5\n04/05/2026,80.4\nTotal,\n",
], ids=["astra mixed year widths", "neon a row that is no date"])
def test_PA9_PN4_dates_that_read_both_ways_are_asked_even_when_a_row_does_not_read(page, served, data):
    """PA9 (Astra MUST FIX 5), PN4 (Neon 4): day first and month first read as many rows as each other and give other
    days, but one row reads in neither (a 4-digit year among 2-digit ones, a Total row). The tie goes to day first
    unasked. The page must ask how the dates are written."""
    pick(page, "w.csv", data)
    chosen = page.page.input_value("#format-0")
    assert chosen == "", f"the page chose {chosen!r} for dates that read both ways"


# ---------------------------------------------------------------- ranges

def test_PA7_a_unit_changed_after_the_ranges_are_offered_is_the_unit_sent(page, served):
    """PA7 (Astra MUST FIX 8): 2,001 daily weigh-ins of 176, weight_kg. Preview offers ranges; the person changes kg
    to lb, then presses a range. The range must send lb, or the ranges go away until Preview is pressed again."""
    first = date(2026, 12, 16) - timedelta(days=2000)
    lines = ["date,weight_kg"] + [f"{first + timedelta(days=k)},176" for k in range(2001)]
    pick(page, "weights.csv", ("\n".join(lines) + "\n").encode())
    p = page.page
    p.click("#import-go")
    p.wait_for_selector("#import-ranges button", timeout=60_000)
    p.select_option("#unit-weight_unit", "lb")
    if p.locator("#import-ranges button").count() == 0:
        return  # the ranges went away with the change
    with p.expect_navigation(timeout=120_000):
        p.locator("#import-ranges button").nth(0).click()
    body = bodies(page)[-1]
    saved = [m["units"] for m in body.get("mappings", [])]
    assert body["units"].get("weight_unit") == "lb", (
        f"the person chose lb; the range sent units {body['units']}, the mapping saved {saved}")


# ---------------------------------------------------------------- sessions, distances and names

def test_PA16_two_sessions_on_one_day_are_not_merged_and_no_note_is_lost(page, served):
    """PA16 (Astra MUST FIX 6): session_id A and B on one day, notes AM and PM. The page reads session_id as the
    app's id and groups by date only: one session, PM lost. Two sessions, or a question before they are joined."""
    pick(page, "log.csv", b"date,session_id,exercise,weight_kg,reps,notes\n2026-01-02,A,Back Squat,80,5,AM\n"
                          b"2026-01-02,B,Bench Press,60,5,PM\n")
    batch = go(page)
    if batch is None:
        assert "session" in said(page).lower(), f"refused for another reason: {said(page)!r}"
        return
    sessions = [r for r in staged_rows(served.user_id) if r["kind"] == "lift_session"]
    notes = [s.get("notes") for s in sessions]
    assert len(sessions) == 2 and sorted(notes) == ["AM", "PM"], f"staged {len(sessions)} sessions, notes {notes}"


@pytest.mark.parametrize("data, exercise, notes", [
    (b"Date,Exercise,Reps,Weight (kg),Distance (m),Duration (s)\n2026-01-02,Outdoor Run,,,5000,1800\n",
     "Outdoor Run", None),
    (b"Date,Exercise,Weight (kg),Reps,Duration (s),Distance (m),Notes\n2026-12-10,Back Squat,100,5,,,Heavy\n"
     b"2026-12-10,Rowing,,,1200,5000,Steady\n", "Rowing", "Steady"),
], ids=["astra a run", "neon a row beside a lift, with notes"])
def test_PA22_PN5_a_lift_file_row_that_becomes_cardio_keeps_its_distance_and_notes(page, served, data, exercise,
                                                                                    notes):
    """PA22 (Astra MUST FIX 7), PN5 (Neon 5, case A): a lift file's row with only a time and a distance in metres goes
    as cardio, but only the distance field is copied: 5000 m (and the row's notes) are dropped unsaid."""
    pick(page, "log.csv", data)
    batch = go(page)
    assert batch is not None, said(page)
    assert publish(page), page.page.inner_text("main")[:600]
    rows = cardio_rows(served.user_id)  # the file's one cardio row, under whatever name Spotter read it as
    got = [(r["exercise"], r["distance_km"], r["notes"]) for r in rows]
    assert rows and rows[0]["distance_km"] and float(rows[0]["distance_km"]) == 5.0 and (
        notes is None or notes in (rows[0]["notes"] or "")), (
        f"the file's {exercise} row stored as (exercise, distance_km, notes): {got}")


@pytest.mark.parametrize("sets", [
    [{"exercise_title": "Forearm Plank", "duration_seconds": 45}],
    [{"exercise_title": "Zorbo Hollow Hold", "duration_seconds": 45}],
    [{"exercise_title": "Weighted Plank", "duration_seconds": 60},
     {"exercise_title": "Weighted Plank", "weight_kg": 10, "duration_seconds": 45}],
], ids=["Forearm Plank unweighted 45 s", "a name on no list unweighted 45 s", "a hold with and without a weight"])
def test_PN5_an_unknown_hold_is_previewed_as_a_lift_hold(page, served, sets):
    """PN5 (Neon 5, case B): an unknown hold with no weight goes to cardio (where a hold under a minute is refused),
    and one with a weighted and an unweighted set is sent as two own exercises of one name, and the preview is
    refused. Each set must preview, a hold of a lift."""
    pick(page, "workouts.csv", hevy(*sets))
    batch = go(page)
    assert batch is not None, f"the preview was refused: {said(page)!r}; own exercises made {sorted(own_of(served.user_id))}"
    rows = staged_rows(served.user_id)
    holds = [x.get("time_s") for r in rows if r["kind"] == "lift_session" for x in r["sets"]]
    cardio = [(r["exercise"], r["minutes"]) for r in rows if r["kind"] == "cardio_entry"]
    assert sorted(holds) == sorted(str(x["duration_seconds"]) for x in sets) and not cardio, (
        f"staged holds {holds}, cardio {cardio}")


# ---------------------------------------------------------------- a changed choice is drawn again

LONG = "Zzzq Band Pull-Apart with External Rotation and Scapular Retraction"


@pytest.mark.parametrize("case", ["astra", "neon", "adjustment"])
def test_PA23_PN8_a_name_brought_in_by_an_option_is_offered_before_anything_is_sent(page, served, case):
    """PA23 (Astra SHOULD FIX 23), PN8 (Neon 8): unticking Leave out warm-up sets (or the calorie adjustment) changes
    the rows but does not draw the names step again: a new own exercise is made unoffered, or Preview names one with
    no control on the page. The name must be offered once the box is unticked."""
    if case == "astra":
        pick(page, "workouts.csv", hevy({"exercise_title": "Squat (Machine)", "set_type": "warmup", "weight_kg": 40,
                                         "reps": 5}))
        box, name = "#option-warmups-0", "Squat (Machine)"
    elif case == "neon":
        pick(page, "workouts.csv", hevy({"exercise_title": LONG, "set_type": "warmup", "weight_kg": 0, "reps": 15},
                                        {"exercise_title": "Back Squat", "weight_kg": 100, "reps": 5}))
        box, name = "#option-warmups-0", LONG
    else:
        pick_file(page, FIXTURES / "mfp_exercise.csv")
        box, name = "#option-adjustment-0", "MFP iOS calorie adjustment"
    page.page.uncheck(box)
    shown = names_shown(page)
    assert name in shown, f"after unticking, the names step offers {sorted(shown)}, not {name!r}"


@pytest.mark.parametrize("control, value", [("#field-0-2", None), ("#kind-0", None), ("#format-0", None)])
def test_PN12_keyboard_focus_stays_on_the_control_the_person_changed(page, served, control, value):
    """PN12 (Neon 12): a column, kind or date format changed by keyboard redraws the mapping, and focus drops to the
    page's body. It must stay on the control the person changed."""
    pick(page, "w.csv", b"date,weight_kg,comment\n2026-12-10,80.5,x\n")
    p = page.page
    before = p.input_value(control)
    p.focus(control)
    p.keyboard.press("ArrowDown")
    p.wait_for_timeout(300)
    after = p.input_value(control)
    assert after != before, f"the keyboard did not change {control} ({before!r}): the probe could not run"
    active = p.evaluate("document.activeElement && (document.activeElement.id || document.activeElement.tagName)")
    assert active == control[1:], f"after the change, focus is on {active!r}"


# ---------------------------------------------------------------- zips

def test_PA20_a_stored_zip_entry_that_opens_to_more_than_it_says_is_refused(page, served):
    """PA20 (Astra SHOULD FIX 22): lying(zipped({"a.csv": CSV}, method=ZIP_STORED)): the entry says 10 bytes. Stored
    entries skip the declared-size check and open anyway. It must be refused, and nothing sent."""
    pick(page, "lying.zip", lying(zipped({"a.csv": CSV}, method=zipfile.ZIP_STORED)), "application/zip")
    assert page.page.is_hidden("#import-map") and "more than it says" in shown_problem(page), (
        f"the zip opened: tags {tags(page) if page.page.is_visible('#import-map') else []}, said {shown_problem(page)!r}")
    assert page.posts == []


@pytest.mark.parametrize("manifest", [b'format_version,file,rows\n3,bodyweight.csv,1\n"', b""],
                         ids=["an unclosed quote", "empty"])
def test_PA13_PN10_an_unreadable_manifest_blocks_the_spotter_archive(page, served, make_user, manifest):
    """PA13 (Astra MUST FIX 15), PN10 (Neon 10, its second case): manifest.csv present but unreadable (a quote never
    closed, or 0 bytes) is set aside as not imported, the version is never checked, and the rest opens as the
    pilot's export. A present, unreadable manifest must block the archive."""
    _, files = an_export(make_user)
    pick(page, "spotter-export.zip", zip_of({"manifest.csv": manifest, "bodyweight.csv": files["bodyweight.csv"]}),
         "application/zip")
    assert page.page.is_hidden("#import-map"), (
        f"the archive opened: tags {tags(page)}; said {page.page.inner_text('#import-map')[:300]!r}")


def test_PN10_a_zip_with_windows_paths_is_read_for_its_manifest(page, served, make_user):
    """PN10 (Neon 10): a zip written with backslash paths (export\\manifest.csv of format 3). The name is never split
    on the backslash, so the manifest is not found and the newer export is opened."""
    _, files = an_export(make_user)
    data = windows_paths({"export|manifest.csv": b"format_version,file,row_count\r\n3,bodyweight.csv,1\r\n",
                          "export|bodyweight.csv": files["bodyweight.csv"].encode("utf-8"),
                          "export|README.txt": b"Spotter export\r\nEach file is one table.\r\n"})
    assert b"export\\manifest.csv" in data
    pick(page, "export.zip", data, "application/zip")
    assert "newer than this page reads" in shown_problem(page) and page.page.is_hidden("#import-map"), (
        f"the format 3 export opened: tags {tags(page) if page.page.is_visible('#import-map') else []}")


def test_PN10_a_readme_in_a_windows_zip_is_passed_over(page, served):
    """PN10 (Neon 10): export\\README.txt fails the readme test on its full name and is read as a CSV file."""
    pick(page, "export.zip", windows_paths({"export|weights.csv": b"date,weight_kg\n2026-12-10,80.5\n",
                                            "export|README.txt": b"About this export\nEach file is one table.\n"}),
         "application/zip")
    heads = page.page.locator(".map-file h3").all_inner_texts()
    assert len(heads) == 1 and "README" not in page.page.inner_text("#import-map"), f"files shown: {heads}"


def test_PA14_a_set_is_joined_to_the_session_of_its_own_folder(page, served, make_user):
    """PA14 (Astra MUST FIX 9): a/lift_sessions.csv holds session 1 on Jan 1, b/lift_sessions.csv session 1 on Feb 1,
    and b/lift_sets.csv a set of session 1. With a first, the set takes Jan 1 and a's notes. The set must go with
    b's session, or the archive is refused."""
    them = make_user(time_zone="UTC").id
    ok(services.log_lifts(them, {"date": "2026-02-01", "new_session": True, "notes": "B notes", "sets": [
        {"exercise": "Back Squat", "exact": True, "weight_kg": 100, "reps": 5}]}, "web"))
    files = ok(export.export_data(them))["files"]
    pick(page, "two.zip", zip_of({"a/lift_sessions.csv": rewritten(files["lift_sessions.csv"], date="2026-01-01",
                                                                   notes="A notes"),
                                  "b/lift_sessions.csv": files["lift_sessions.csv"],
                                  "b/lift_sets.csv": files["lift_sets.csv"]}), "application/zip")
    if page.page.is_hidden("#import-map"):
        return  # refused whole, nothing sent
    batch = go(page)
    sessions = [(r["date"], r.get("notes")) for b in bodies(page) for r in b["rows"] if r["kind"] == "lift_session"]
    assert batch is None and not sessions or sessions == [("2026-02-01", "B notes")], (
        f"the set from b/ was sent in the session {sessions}")


def test_PN14_a_zip_whose_stored_entry_lies_past_the_bound_is_refused_whole(page, served):
    """PN14 (Neon 14, item 3: a stored entry past 50 MB is not a whole-zip refusal). An honest deflated a.json of
    49.95 MB and a stored b.csv whose directory says 10 bytes: the stored file tips the zip past 50 MB and is only set
    aside, and the zip opens. A zip that opens to more than it says is refused whole."""
    big = b"[" + b" " * (int(49.95 * 1024 * 1024) - 2) + b"]"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(zipfile.ZipInfo("a.json"), big, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr(zipfile.ZipInfo("b.csv"), b"date,weight_kg\n" + b"2026-12-10,80.5\n" * 12000,
                   compress_type=zipfile.ZIP_STORED)
    data = bytearray(out.getvalue())
    k = data.find(b"PK\x01\x02", data.find(b"PK\x01\x02") + 4)  # the stored entry's directory record
    data[k + 24:k + 28] = (10).to_bytes(4, "little")
    pick(page, "two.zip", bytes(data), "application/zip")
    problem = shown_problem(page)
    print(f"RECORD PN14 stored past the bound: map shown {page.page.is_visible('#import-map')}; said {problem!r}")
    assert page.page.is_hidden("#import-map") and "more than" in problem, (
        f"the zip was not refused as opening to more than it says: said {problem!r}; "
        f"{page.page.inner_text('#import-map')[:300] if page.page.is_visible('#import-map') else ''!r}")


# ---------------------------------------------------------------- saved mappings and names

def test_PN6_a_headerless_files_saved_mapping_is_not_applied_to_another_headerless_file(page, served):
    """PN6 (Neon 6): a headerless file (14/12/2026, day first, kg) is sent with Remember on. A later headerless file
    of US dates in lb (04/05/2026) is matched by its made-up column names and read day first and in kg unasked."""
    pick(page, "a.csv", b"14/12/2026,80.5\n")
    page.page.select_option("#field-0-1", "weight")
    page.page.select_option("#unit-weight_unit", "kg")
    send(page)
    page.page.goto(f"{page.base_url}/settings/import")
    pick(page, "b.csv", b"04/05/2026,176.4\n")
    form, filled = page.page.input_value("#format-0"), page.page.input_value("#unit-weight_unit")
    assert form == "", f"tags {tags(page)}: the second file's dates are read as {form!r}, its weights in {filled!r}"


def test_PA18_a_saved_name_choice_does_not_override_a_new_exact_exercise_unshown(page, served):
    """PA18 (Astra MUST FIX 20): Zorbo Sled Drive mapped to Back Squat, previewed with Remember on, cancelled; then
    the person makes Zorbo Sled Drive their own exercise. The same file again sends Back Squat, with no names step.
    The new exact name is sent, or the conflict is shown."""
    data = f"date,exercise,weight_kg,reps\n2026-12-10,{SLED},60,5\n".encode()
    pick(page, "log.csv", data)
    page.page.get_by_label(SLED, exact=True).select_option("Back Squat")
    send(page)
    with page.page.expect_navigation():
        page.page.click("button[value=cancel]")
    ok(exercises_own.create(served.user_id, SLED, "reps", None, "web"))
    page.page.goto(f"{page.base_url}/settings/import")
    pick(page, "log.csv", data)
    offered = SLED in names_shown(page)
    send(page)
    sent = [x["exercise"] for r in bodies(page)[-1]["rows"] for x in r.get("sets", [])]
    assert offered or sent == [SLED], f"the names step offers {SLED}: {offered}; the set was sent as {sent}"


def test_PN7_an_earlier_preview_ending_does_not_take_away_a_name_a_published_import_kept(page, served):
    """PN7 (Neon 7): preview 1 keeps Cycling as the person's name for Stationary Bike. The file is picked again in lb,
    previewed (the name exists, so preview 2 records nothing) and imported. Preview 1 then ends (cancelled here, as
    in another tab; expiry runs the same code): it deletes the name the published import relied on."""
    uid = served.user_id
    pick_file(page, FIXTURES / "hevy_workouts.csv")
    page.page.get_by_label("Cycling", exact=True).select_option("Stationary Bike")
    first = send(page)
    assert names_of(uid).get("Cycling") == "Stationary Bike"
    page.page.goto(f"{page.base_url}/settings/import")
    pick_file(page, FIXTURES / "hevy_workouts.csv")
    page.page.select_option("#unit-weight_unit", "lb")
    second = send(page)
    assert second != first and publish(page), page.page.inner_text("main")[:600]
    ok(import_file.cancel(uid, first))
    assert names_of(uid).get("Cycling") == "Stationary Bike", (
        f"after preview 1 ended, the person's names are {names_of(uid)}; own exercises {sorted(own_of(uid))}")


def test_PA10_a_cancelled_preview_puts_back_an_existing_exercises_link(page, served, make_user):
    """PA10 (Astra MUST FIX 21): the person's hidden own lift, logged, a kind of Back Squat. A Spotter archive holds
    the same lift, a kind of Bench Press. Its preview changes the link; cancel hides the lift again but leaves the new
    link. Cancel must put back what was there."""
    uid = served.user_id
    made = ok(exercises_own.create(uid, SLED, "reps", "Back Squat", "web"))["exercise"]
    ok(services.log_lifts(uid, {"date": "2026-12-01", "new_session": True, "sets": [
        {"exercise": SLED, "exact": True, "weight_kg": 60, "reps": 5}]}, "web"))
    ok(exercises_own.hide(uid, made["id"], "web"))
    before = {k: own_of(uid)[SLED][k] for k in ("linked_to", "hidden", "records", "kind")}
    them = make_user(time_zone="UTC").id
    ok(exercises_own.create(them, SLED, "reps", "Bench Press", "web"))
    ok(services.log_lifts(them, {"date": "2026-12-09", "new_session": True, "sets": [
        {"exercise": SLED, "exact": True, "weight_kg": 70, "reps": 5}]}, "web"))
    pick(page, "spotter-export.zip", zip_of(ok(export.export_data(them))["files"]), "application/zip")
    send(page)
    during = {k: own_of(uid)[SLED][k] for k in before}
    with page.page.expect_navigation():
        page.page.click("button[value=cancel]")
    after = {k: own_of(uid).get(SLED, {}).get(k) for k in before}
    print(f"RECORD PA10: before {before}; while previewed {during}; after cancel {after}")
    assert after == before, f"before the preview {before}; after its cancel {after}"


# ---------------------------------------------------------------- the server's side of a preview

def test_PA11_a_second_preview_of_the_same_rows_says_its_own_left_out_rows(page, served):
    """PA11 (Astra MUST FIX 10): the same weigh-in previewed, then the same file with a row dated "missing" (left out
    on the page). The rows to write are the same, so the first batch is handed back with its zero left out. The
    second preview must say its one row left out."""
    pick(page, "w.csv", b"date,weight_kg\n2026-01-02,80\n")
    first = send(page)
    page.page.goto(f"{page.base_url}/settings/import")
    pick(page, "w.csv", b"date,weight_kg\n2026-01-02,80\nmissing,81\n")
    second = send(page)
    sent_left = bodies(page)[-1]["left_out"]
    groups = {g["key"]: g for g in import_file.view(served.user_id, second)["groups"]}
    left = groups.get("left_out", {}).get("rows", 0) + groups.get("invalid", {}).get("rows", 0)
    assert left == 1, (f"batches {first} and {second}; the page sent left_out {sent_left}; the second preview says "
                       f"{ {k: g['rows'] for k, g in groups.items()} }")


def test_PA21_an_archive_of_only_own_exercises_can_be_restored(page, served, make_user):
    """PA21 (Astra MUST FIX 18): an account with one own exercise and no entries is exported. The page offers the
    exercise, then Preview stops: "No row could be made". The person must be able to bring it back for good."""
    them = make_user(time_zone="UTC").id
    ok(exercises_own.create(them, "Zorbo Lonely Press", "reps", None, "web"))
    pick(page, "spotter-export.zip", zip_of(ok(export.export_data(them))["files"]), "application/zip")
    offered = "Zorbo Lonely Press" in names_shown(page)
    batch = go(page)
    if batch is not None:
        publish(page)
    status = import_file.view(served.user_id, batch)["status"] if batch is not None else None
    mine = own_of(served.user_id)
    assert "Zorbo Lonely Press" in mine and status in (None, "published"), (
        f"offered {offered}; Preview said {said(page)!r}; batch {batch} {status}; own exercises {sorted(mine)}")


# ---------------------------------------------------------------- the round trip

def test_PA8_PN13_a_cardio_entry_with_no_estimate_comes_back_with_none(page, served, make_user):
    """PA8 (Astra MUST FIX 16), PN13 (Neon 13, case B): a Treadmill Walk logged before the first weigh-in has no
    calorie estimate. Exported and read into a fresh account, the import writes the weigh-in first and estimates the
    walk from it. Both blanks must come back blank."""
    today = db.utcnow().date()
    them = make_user(time_zone="UTC").id
    ok(services.log_cardio(them, {"exercise": "Treadmill Walk", "minutes": 30, "distance_km": 3,
                                  "date": (today - timedelta(days=16)).isoformat()}, "web"))
    ok(services.log_bodyweight(them, {"kg": 80, "mode": "reading", "date": (today - timedelta(days=7)).isoformat()},
                               "web"))
    kept = ("estimated_kcal", "estimate_weight_kg")
    [before] = cardio_rows(them)
    assert not any(before[k] for k in kept), f"the probe's premise: the walk is logged with no estimate: {before}"
    pick(page, "spotter-export.zip", zip_of(ok(export.export_data(them))["files"]), "application/zip")
    send(page)
    assert publish(page), page.page.inner_text("main")[:600]
    [after] = cardio_rows(served.user_id)
    assert {k: after[k] for k in kept} == {k: before[k] for k in kept}, f"before {before}; after {after}"


def test_PA17_PN13_a_hidden_exercise_whose_only_session_was_deleted_comes_back_hidden(page, served, make_user):
    """PA17 (Astra MUST FIX 17), PN13 (Neon 13, case A): an own lift logged once, its session deleted, the lift hidden,
    exported beside a live weigh-in. Read into a fresh account, the deleted session is left out, and confirming deletes
    the hidden lift. It must come back hidden."""
    them = make_user(time_zone="UTC").id
    made = ok(exercises_own.create(them, "Zorbo Old", "reps", None, "web"))["exercise"]
    session = ok(services.log_lifts(them, {"date": "2026-12-05", "new_session": True, "sets": [
        {"exercise": "Zorbo Old", "exact": True, "weight_kg": 50, "reps": 5}]}, "web"))["id"]
    ok(services.delete_entry(them, "lift_session", session))
    ok(exercises_own.hide(them, made["id"], "web"))
    ok(services.log_bodyweight(them, {"kg": 80, "mode": "reading", "date": "2026-12-10"}, "web"))
    files = ok(export.export_data(them))["files"]
    own = [r for r in csv.DictReader(io.StringIO(files["own_exercises.csv"].lstrip("\ufeff"))) if r["row"] == "exercise"]
    assert [(r["name"], r["hidden"]) for r in own] == [("Zorbo Old", "true")], f"the probe's premise: {own}"
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    send(page)
    assert publish(page), page.page.inner_text("main")[:600]
    mine = own_of(served.user_id)
    assert "Zorbo Old" in mine and mine["Zorbo Old"]["hidden"], f"after the import, own exercises: {mine}"


# ---------------------------------------------------------------- Neon 14: the rest

def test_PN14_two_columns_mapped_to_one_field_never_double_a_weigh_in(page, served):
    """PN14 (Neon 14, item 1): weight_kg and weight_lb both mapped to Weight. The body path sends a weigh-in for each,
    two on one day, the lb number read in kg. One weigh-in a row, or the page says the field is mapped twice."""
    pick(page, "w.csv", b"date,weight_kg,weight_lb\n2026-12-10,80,176.4\n")
    page.page.select_option("#field-0-2", "weight")
    go(page)
    weighed = [(r["date"], r["weight"]) for b in bodies(page) for r in b["rows"] if r["kind"] == "bodyweight"]
    assert len(weighed) <= 1, f"one row of the file was sent as {weighed}; the page said {said(page)!r}"


def test_PN14_food_rows_timed_on_one_day_records_how_they_are_grouped(page, served):
    """PN14 (Neon 14, item 2; a product choice: whether a day's foods go as one food_entry row). Records the rows
    sent for two foods timed on one day, and asserts only that both are kept."""
    pick(page, "food.csv", b"date,meal,description,kcal\n2026-12-10T08:00:00Z,breakfast,Oats,300\n"
                           b"2026-12-10T13:00:00Z,lunch,Rice,500\n")
    send(page)
    sent = [(r["date"], [e["description"] for e in r["entries"]]) for r in bodies(page)[-1]["rows"]]
    assert publish(page), page.page.inner_text("main")[:600]
    stored = export.export_data(served.user_id)["files"]["food_entries.csv"]
    eaten = sorted(r["description"] for r in csv.DictReader(io.StringIO(stored.lstrip("\ufeff"))))
    print(f"RECORD PN14 food: sent {sent}; stored {eaten}")
    assert eaten == ["Oats", "Rice"]


def test_PN14_the_file_picker_is_cleared_so_the_same_file_can_be_picked_again(page, served):
    """PN14 (Neon 14, item 3): picker.value is never cleared, so picking a fixed file of the same name fires no change.
    Once read, the picker holds no file."""
    pick(page, "w.csv", b"date,weight_kg\n2026-12-10,80.5\n")
    held = page.page.evaluate("document.getElementById('import-pick').value")
    assert held == "", f"after reading, the picker still holds {held!r}"


def test_PN14_a_slow_file_read_after_a_newer_pick_does_not_replace_it(page, served):
    """PN14 (Neon 14, item 3): take() has no guard, so an older slow zip that finishes after a newer small file is
    drawn over it. The newer pick must stay. The two picks are made one after the other in the page (as a person picks
    a file, then at once the right one): Playwright's own two calls are too far apart for the zip to be still open."""
    # A zip whose 45 MB entry inflates in many steps, each one a turn of the page's event loop: the newer pick is read
    # and drawn while it is still opening. Its other file opens; the big one is too long to read and is set aside.
    big = zipped({"a.csv": b"date,weight_kg\n2026-12-01,79.5\n", "big.csv": b"x\n" * (45 * 1024 * 512)})
    p = page.page
    p.evaluate("""big => {
        window.__said = [];
        const s = document.getElementById('import-status'), picker = document.getElementById('import-pick');
        new MutationObserver(() => window.__said.push(s.textContent)).observe(s, {childList: true,
            characterData: true, subtree: true});
        const files = [new File([new Uint8Array(big)], 'big.zip', {type: 'application/zip'}),
                       new File(['date,weight_kg\\n2026-12-10,80.5\\n'], 'small.csv', {type: 'text/csv'})];
        for (const f of files) {
            const dt = new DataTransfer();
            dt.items.add(f);
            picker.files = dt.files;
            picker.dispatchEvent(new Event('change'));
        }
    }""", list(big))
    p.wait_for_selector("#import-map:not([hidden])", timeout=30_000)
    try:
        p.wait_for_function("document.getElementById('import-status').textContent.includes('big.zip')", timeout=15_000)
    except Exception:  # noqa: BLE001 - the older read never drew: what the probe wants
        pass
    heads = p.locator(".map-file h3").all_inner_texts()
    order = [x for x in p.evaluate("window.__said") if x.startswith("Read ")]
    print(f"RECORD PN14 race: the status said {order}")
    assert [h.split(" ")[0] for h in heads] == ["small.csv"], f"after both picks the page shows {heads}; said {order}"


def test_PN14_a_change_on_the_page_does_not_change_the_saved_mapping_it_started_from(page, served):
    """PN14 (Neon 14, item 3): options = memo.options mutates the saved mapping in place. The person unticks Leave out
    warm-up sets, then picks the same file again: the saved mapping (warm-ups left out) must fill it again."""
    pick_file(page, FIXTURES / "hevy_workouts.csv")
    page.page.get_by_label("Squat (Machine)", exact=True).select_option("Leg Press")
    page.page.get_by_label("Cycling", exact=True).select_option("Stationary Bike")
    page.page.select_option("#unit-weight_unit", "lb")
    send(page)
    page.page.goto(f"{page.base_url}/settings/import")
    pick_file(page, FIXTURES / "hevy_workouts.csv")
    assert page.page.is_checked("#option-warmups-0")
    page.page.uncheck("#option-warmups-0")
    pick_file(page, FIXTURES / "hevy_workouts.csv")
    assert tags(page) == ["Hevy: recognised"]
    assert page.page.is_checked("#option-warmups-0"), "the saved mapping leaves warm-ups out; the page now says not"


def test_PN14_a_second_click_on_a_days_choice_is_not_refused(page, served):
    """PN14 (Neon 14, item 4): the same choose form sent twice (a double click). The second is refused 400
    (preview_changed). A repeated form must land on the batch again."""
    ok(services.log_bodyweight(served.user_id, {"kg": 80, "mode": "reading", "date": "2026-12-10"}, "web"))
    pick(page, "w.csv", b"date,weight_kg\n2026-12-10,81\n")
    batch = send(page)
    page.page.goto(f"{page.base_url}/settings/import?batch={batch}&review=1")
    hidden, buttons = form_fields(page, "choose")
    assert hidden is not None, page.page.inner_text("main")[:600]
    first = post_form(page, {**hidden, "choice": "file"})
    second = post_form(page, {**hidden, "choice": "file"})
    alert = second.text()[second.text().find('role="alert"'):][:300]
    assert first.status == 200 and second.status != 400, f"statuses {first.status}, {second.status}: {alert}"


def test_PN14_a_refused_choice_keeps_the_person_on_their_batch(page, served):
    """PN14 (Neon 14, item 4): a choose refused for an error that names no batch (an invalid choice) drops batch_id,
    as the form posts to /settings/import with no ?batch=. The page must still show that batch."""
    ok(services.log_bodyweight(served.user_id, {"kg": 80, "mode": "reading", "date": "2026-12-10"}, "web"))
    pick(page, "w.csv", b"date,weight_kg\n2026-12-10,81\n")
    batch = send(page)
    page.page.goto(f"{page.base_url}/settings/import?batch={batch}&review=1")
    hidden, _ = form_fields(page, "choose")
    assert hidden is not None, page.page.inner_text("main")[:600]
    out = post_form(page, {**hidden, "choice": "bogus"})
    text = out.text()
    assert "Check before you import" in text, (
        f"status {out.status}; the page shows no preview: {text[text.find('<main'):][:600]}")


def test_PN14_a_second_click_on_undo_is_not_refused(page, served):
    """PN14 (Neon 14, item 4): the undo form sent twice. The second is refused 400 (already undone). A repeated form
    must land on the undone batch."""
    pick_file(page, FIXTURES / "hevy_measurements.csv")
    batch = send(page)
    assert publish(page)
    page.page.goto(f"{page.base_url}/settings/import?batch={batch}&undo=1")
    hidden, buttons = form_fields(page, "undo")
    assert hidden is not None, page.page.inner_text("main")[:600]
    fields = {**hidden, **dict(b for b in buttons if b[0] == "action")}
    first = post_form(page, fields)
    second = post_form(page, fields)
    assert first.status == 200 and second.status != 400, f"statuses {first.status}, {second.status}"


def test_PN14_a_double_click_on_preview_stages_one_batch(page, served):
    """PN14 (Neon 14, item 4): send() leaves Preview enabled. A double click must still stage one batch."""
    pick(page, "w.csv", b"date,weight_kg\n2026-12-10,80.5\n")
    with page.page.expect_navigation():
        page.page.dblclick("#import-go")
    page.page.wait_for_load_state("load")
    assert batches(served.user_id) == 1, f"{batches(served.user_id)} batches from one double click ({len(page.posts)} posts)"


# ---------------------------------------------------------------- Neon 15 and Astra's note

def test_PN15_the_meals_table_fits_a_375_px_phone(page, served):
    """PN15 (Neon 15): the meals step's table is not stacked like the others, so on a phone it scrolls sideways."""
    page.page.set_viewport_size({"width": 375, "height": 800})
    pick(page, "food.csv", b"date,meal,description,kcal\n2026-12-10,Second Breakfast Before The Long Gym Session,Oats,300\n")
    wide = page.page.evaluate("""() => {
        const wrap = document.querySelector('.map-meals .table-wrap');
        return wrap ? [wrap.scrollWidth, wrap.clientWidth, document.documentElement.scrollWidth] : null;
    }""")
    assert wide is not None, "no meals step was drawn"
    assert wide[0] <= wide[1] and wide[2] <= 375, f"at 375 px: the meals table {wide[0]} px in {wide[1]} px, page {wide[2]}"


def test_PN15_the_date_choices_fit_a_375_px_phone(page, served):
    """PN15 (Neon 15): .field-row stays two columns below 720 px on the import page. Asserted: nothing of a row of
    choices runs past a 375 px screen; recorded: whether its two choices stack."""
    page.page.set_viewport_size({"width": 375, "height": 800})
    pick(page, "w.csv", b"date,weight_kg\n2026-12-10,80.5\n")
    boxes = page.page.evaluate("""() => Array.from(document.querySelectorAll('#import-map .field-row')).map(row =>
        Array.from(row.children).map(c => { const r = c.getBoundingClientRect(); return [Math.round(r.left),
        Math.round(r.right), Math.round(r.top)]; }))""")
    print(f"RECORD PN15 field-row at 375 px (left, right, top of each choice): {boxes}")
    assert all(right <= 375 for row in boxes for _, right, _ in row), boxes
    assert page.page.evaluate("document.documentElement.scrollWidth") <= 375


def test_PN15_an_exercise_named_proto_is_saved_with_the_mapping(page, served):
    """PN15 (Neon 15): names.lift is a plain object, so an exercise named __proto__ is dropped from the saved
    mapping's names."""
    pick(page, "log.csv", b"date,exercise,weight_kg,reps\n2026-12-10,__proto__,60,5\n")
    go(page)
    names = [m.get("names", {}).get("lift", {}) for b in bodies(page) for m in b.get("mappings", [])]
    assert names and "__proto__" in names[-1], f"the mapping's lift names sent: {names}"


def test_PA24_a_food_files_quantity_and_fat_are_kept_as_the_docs_say(page, served):
    """PA24 (Astra NOTE 24): docs/rebirth.md (Stage 9, fix job F) says the page picks plain macro columns such as
    Fat (g) and a portion such as Quantity, and keeps them as written. tests/browser/test_import_guess.py:112 expects
    both left out. This guards the documented behaviour; the older test is the owner's to rule on."""
    pick(page, "food.csv", b"Date,Name,Type,Quantity,Calories,Fat (g)\n2026-12-10,Rice,Lunch,1,300,2\n"
                           b"2026-12-10,Apple,Snacks,1,95,0\n")
    assert [page.page.input_value(f"#field-0-{c}") for c in range(6)] == [
        "date", "description", "meal", "portion", "kcal", "fat_g"]
    send(page)
    [day] = staged_rows(served.user_id)
    assert day["entries"] == [{"description": "Rice", "kcal": "300", "meal": "lunch", "fat_g": "2", "portion": "1"},
                              {"description": "Apple", "kcal": "95", "meal": "snack", "fat_g": "0", "portion": "1"}]
