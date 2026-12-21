"""Stage 9 probes, the page side, in Chromium: each test answers one of the two outside reviewers' questions (Astra's
A1 to A24, Neon's N1 to N22; the ids are in each docstring) that needs app/static/import.js to run. A probe passes when
the page does what a person would rightly expect, and fails when the suspected fault is real. A probe whose right
answer is the owner's product choice records what happens (lines starting RECORD, shown with -rP) and asserts only
what is not in question. Every input is made here from synthetic data, or exported from a synthetic account. The
server side is tests/test_rebirth_stage9_probes.py."""

import csv
import io
import json
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import db, fitness_store, measure_store, services
from app import weight_store as store
from app.models import Exercise
from app.services import context_activity, exercises_own, export, import_file

from .test_import_own import names_of, own_of, rows_field
from .test_import_page import every_set, ok, pick, send, staged_rows, tags, zipped
from tests.test_rebirth_import_batch import run, weigh
from tests.test_rebirth_import_page import staged, yes
from tests.test_rebirth_memory import choose, save

SLED = "Zorbo Sled Drive"
MEALS = {"breakfast", "lunch", "dinner", "snack"}


def zip_of(files: dict) -> bytes:
    return zipped({n: v.encode("utf-8") if isinstance(v, str) else v for n, v in files.items()})


def table(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def shown_problem(watched) -> str:
    p = watched.page
    return p.inner_text("#import-problem") if p.is_visible("#import-problem") else ""


def an_export(make_user, *rows, notes=False) -> tuple[int, dict]:
    """A synthetic account with these rows imported, exported: (its id, the export's files)."""
    them = make_user(time_zone="UTC").id
    ok(yes(them, staged(them, *(rows or (weigh("2026-12-10", 80.5),)))))
    return them, ok(export.export_data(them, notes=notes))["files"]


def confirm(watched):
    with watched.page.expect_navigation():
        watched.page.click("button[value=confirm]")
    assert "Imported" in watched.page.inner_text("main"), watched.page.inner_text("main")[:600]


HEVY = ("title", "start_time", "end_time", "description", "exercise_title", "superset_id", "exercise_notes",
        "set_index", "set_type", "weight_kg", "reps", "distance_km", "duration_seconds", "rpe")


def hevy(*sets) -> bytes:
    """A Hevy workouts file: each set {exercise_title, weight_kg, reps, duration_seconds}, one workout."""
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=HEVY, lineterminator="\n")
    w.writeheader()
    for k, x in enumerate(sets):
        w.writerow({"title": "Day", "start_time": "10 Dec 2026, 18:30", "end_time": "10 Dec 2026, 19:30",
                    "set_index": k, "set_type": "normal", **x})
    return out.getvalue().encode()


# ---------------------------------------------------------------- a Spotter export, read back

@pytest.mark.parametrize("extra", ["a climb", "private notes"])
def test_a_spotter_export_with_a_climb_or_private_notes_opens_on_the_page(page, served, make_user, extra):
    """A6, N1: an account that logged a climb, or an export with Include my private notes ticked, adds a JSON file
    holding more than one list. The export still opens on the import page."""
    them = make_user(time_zone="UTC").id
    ok(yes(them, staged(them, weigh("2026-12-10", 80.5))))
    if extra == "a climb":
        assert context_activity.record_climb(them, on=date(2026, 12, 12), scale="V", grade="V4", attempts=3,
                                             completed=True, key="climb-key-probe-1", approved=True)["status"] == \
            "recorded"
        files = ok(export.export_data(them))["files"]
        assert "athlete_context.json" in files
    else:
        choose(them, True, True)
        ok(save(them))
        files = ok(export.export_data(them, notes=True))["files"]
        assert "context.json" in files
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    assert page.page.is_visible("#import-map"), f"the export was refused whole: {shown_problem(page)}"


def test_a_spotter_export_with_an_edited_60_set_workout_opens_on_the_page(page, served, make_user):
    """A7: a session of 60 sets, edited once, keeps a version whose sets fill one cell of fitness_revisions.csv past
    4,096 characters. A file the page never imports must not make the whole export unreadable."""
    them = make_user(time_zone="UTC").id
    sets = [{"exercise": "Back Squat", "exact": True, "weight_kg": 100 + k % 5, "reps": 5} for k in range(60)]
    session = ok(services.log_lifts(them, {"date": "2026-12-10", "new_session": True, "sets": sets}, "web"))["id"]
    with db.new_session() as s:
        revision = s.get(fitness_store.lifts()[0], session).revision
    ok(services.edit_entry(them, "lift_session", session, {"notes": "Edited", "revision": revision}, "web"))
    files = ok(export.export_data(them))["files"]
    longest = max(len(cell) for row in csv.reader(io.StringIO(files["fitness_revisions.csv"])) for cell in row)
    assert longest > 4096, longest
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    assert page.page.is_visible("#import-map"), f"the export was refused whole: {shown_problem(page)}"


def test_a_merged_exercise_does_not_come_back_as_a_separate_exercise_after_the_round_trip(page, served, make_user):
    """A13: the person merged their own lift into Back Squat (hidden, its name kept as theirs for Back Squat). Read
    back into a fresh account, it is not a separate exercise again, and its name still means Back Squat."""
    them = make_user(time_zone="UTC").id
    made = ok(exercises_own.create(them, SLED, "reps", None, "web"))["exercise"]
    ok(services.log_lifts(them, {"date": "2026-12-09", "sets": [
        {"exercise": SLED, "exact": True, "weight_kg": 60, "reps": 5}]}, "web"))
    ok(exercises_own.merge_into(them, made["id"], "Back Squat", "web"))
    files = ok(export.export_data(them))["files"]
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    send(page)  # the person's own exercises and names are made at the preview
    mine, names = own_of(served.user_id), names_of(served.user_id)
    back = SLED in mine and not mine[SLED]["hidden"]
    assert not back and names.get(SLED) == "Back Squat", (
        f"after the round trip {SLED} is {'a shown own exercise' if back else 'not shown'}, and the name points at "
        f"{names.get(SLED)}; the preview said: {import_file.view(served.user_id, int(page.page.url.split('batch=')[1].split('&')[0]))['own']}")


def test_a_treadmill_entry_comes_back_with_every_number_after_the_round_trip(page, served, make_user):
    """A14: a treadmill run with its incline, speed, average heart rate and the machine's calories, exported and read
    back into a fresh account, holds every number it held."""
    them = make_user(time_zone="UTC").id
    ok(services.log_cardio(them, {"exercise": "Treadmill Run", "date": "2026-12-10", "minutes": 30,
                                  "distance_km": 5, "incline_pct": 2, "speed_kmh": 10, "avg_hr": 150,
                                  "machine_kcal": 320}, "web"))
    columns = ("exercise", "minutes", "distance_km", "incline_pct", "speed_kmh", "avg_hr_bpm", "machine_kcal")

    def numbers(files):
        return [tuple(r[c] for c in columns) for r in table(files["cardio_entries.csv"]) if not r["deleted_at"]]

    files = ok(export.export_data(them))["files"]
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    send(page)
    confirm(page)
    after = numbers(ok(export.export_data(served.user_id))["files"])
    assert after == numbers(files), f"before {numbers(files)}, after {after} ({columns})"


def test_text_starting_with_a_formula_sign_comes_back_as_it_was_written(page, served, make_user):
    """A15, N11: the export writes ' before text starting with = + - or @, so a spreadsheet never runs it. Read back,
    each text is what the person wrote: an own lift's name, a session's notes, cardio notes, a food's description."""
    them = make_user(time_zone="UTC").id
    ok(exercises_own.create(them, "+10kg Dip", "reps", None, "web"))
    ok(services.log_lifts(them, {"date": "2026-12-09", "new_session": True, "notes": "- tired", "sets": [
        {"exercise": "+10kg Dip", "exact": True, "weight_kg": 10, "reps": 8}]}, "web"))
    ok(yes(them, staged(them, {**run("2026-12-10"), "notes": "@coach"}, {"kind": "food_entry", "date": "2026-12-11",
                                                                         "entries": [{"description": "+Protein shake",
                                                                                      "kcal": 200, "meal": "snack"}]})))
    files = ok(export.export_data(them))["files"]
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    send(page)
    confirm(page)
    uid = served.user_id
    Session, _ = fitness_store.lifts()
    Food = fitness_store.foods()[1]
    with db.new_session() as s:
        got = {"own": sorted(e.name for e in s.scalars(select(Exercise).where(Exercise.user_id == uid))),
               "session": sorted(x.notes for x in s.scalars(select(Session).where(Session.user_id == uid))),
               "cardio": sorted(x.notes for x in s.scalars(select(fitness_store.cardio_model()).where(
                   fitness_store.cardio_model().user_id == uid))),
               "food": sorted(x.description for x in s.scalars(select(Food).where(Food.user_id == uid)))}
    assert got == {"own": ["+10kg Dip"], "session": ["- tired"], "cardio": ["@coach"], "food": ["+Protein shake"]}, got


def test_a_spotter_export_zipped_by_the_streamed_export_opens_on_the_page(page, served, make_user, tmp_path):
    """N18: the export Settings downloads is streamed into a zip (export.SINK, entries written with zip64 headers).
    The page opens that very zip and reads its entries."""
    them, _ = an_export(make_user, weigh("2026-12-10", 80.5))
    path = tmp_path / "export.zip"
    token = export.SINK.set(path)
    try:
        ok(export.export_data(them))
    finally:
        export.SINK.reset(token)
    pick(page, "spotter-export.zip", path.read_bytes(), "application/zip")
    assert page.page.is_visible("#import-map"), f"the streamed export was refused: {shown_problem(page)}"
    send(page)
    assert [(r["kind"], r["weight"]) for r in staged_rows(served.user_id)] == [("bodyweight", "80.5")]


def test_the_alias_left_out_is_the_one_the_person_chose(page, served, make_user):
    """A21: a Spotter export's own names: one that is a Spotter name as written (not listed on the page), then
    Benchy and Squatto. The person leaves Squatto out: Benchy is still kept, and Squatto is not."""
    them, files = an_export(make_user)
    header = next(csv.reader(io.StringIO(files["own_exercises.csv"].lstrip("\ufeff"))))
    lines = [{"row": "exercise", "name": "Zorbo", "kind": "lift", "records": "reps", "hidden": "false"},
             {"row": "alias", "name": "Bench Press", "alias_for": "Zorbo"},
             {"row": "alias", "name": "Benchy", "alias_for": "Bench Press"},
             {"row": "alias", "name": "Squatto", "alias_for": "Back Squat"}]
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=header, lineterminator="\r\n")
    w.writeheader()
    w.writerows(lines)
    pick(page, "spotter-export.zip", zip_of({**files, "own_exercises.csv": "\ufeff" + out.getvalue()}),
         "application/zip")
    shown = page.page.locator("#import-names-step tr[data-alias] th label").all_inner_texts()
    assert shown == ["Benchy", "Squatto"], shown
    page.page.get_by_label("Squatto", exact=True).select_option("-")
    send(page)
    kept = sorted(a["words"] for a in rows_field(page.posts[-1]).get("aliases", []))
    assert kept == ["Benchy"], f"Squatto was left out on the page; the send keeps {kept}"


def test_a_later_export_format_is_refused_even_when_its_manifest_renames_a_column(page, served, make_user):
    """A23: a format 3 export whose manifest.csv calls its rows column row_count is still refused as newer than the
    page reads, and nothing is sent."""
    _, files = an_export(make_user)
    newer = {"manifest.csv": "format_version,file,row_count\r\n3,bodyweight.csv,1\r\n",
             "bodyweight.csv": files["bodyweight.csv"]}
    pick(page, "spotter-export.zip", zip_of(newer), "application/zip")
    said = shown_problem(page)
    assert "newer than this page reads" in said and page.page.is_hidden("#import-map"), (
        f"the page opened a format 3 export: tags {tags(page) if page.page.is_visible('#import-map') else []}, "
        f"problem {said!r}")


# ---------------------------------------------------------------- zips from other apps

def test_a_zip_made_by_macos_finder_opens_and_its_resource_forks_are_passed_over(page, served):
    """N4: Finder adds __MACOSX/._name.csv, a binary resource fork, beside each file. The zip still opens and the
    real file is read."""
    fork = b"\x00\x05\x16\x07\x00\x02\x00\x00Mac OS X        \x00\x02" + bytes(range(256))
    data = zipped({"weights.csv": b"date,weight_kg\n2026-12-10,80.5\n", "__MACOSX/._weights.csv": fork})
    pick(page, "weights.zip", data, "application/zip")
    assert page.page.is_visible("#import-map"), f"the zip was refused: {shown_problem(page)}"


STRAVA = "Activity ID,Activity Date,Activity Name,Activity Type,Elapsed Time,Distance\n"


def test_a_strava_bulk_export_with_more_than_40_files_opens(page, served):
    """N17: Strava's bulk export holds activities.csv beside one .fit.gz file for each activity. Its CSV is read even
    when the zip holds more than 40 files the page never reads."""
    files = {"activities.csv": (STRAVA + '9000000001,"Dec 10, 2026, 6:12:45 AM",Morning Run,Run,1830,5.02\n').encode()}
    files.update({f"activities/{9000000001 + k}.fit.gz": bytes([k]) * 64 for k in range(44)})
    pick(page, "export_12345.zip", zipped(files), "application/zip")
    assert page.page.is_visible("#import-map"), f"the Strava export was refused: {shown_problem(page)}"


def test_a_strava_zip_with_followers_csv_records_what_is_sent_of_it(page, served):
    """N17 (a product choice: what the page keeps of a CSV it does not recognise in an app's zip). Records how
    followers.csv is shown and what the send carries of it."""
    files = {"activities.csv": (STRAVA + '9000000001,"Dec 10, 2026, 6:12:45 AM",Morning Run,Run,1830,5.02\n').encode(),
             "followers.csv": b"Athlete ID,First Name,Last Name,Date Followed\n77,Ada,Probe,2026-11-02\n"}
    files.update({f"activities/{9000000001 + k}.fit.gz": bytes([k]) * 64 for k in range(5)})
    pick(page, "export_12345.zip", zipped(files), "application/zip")
    assert page.page.is_visible("#import-map"), shown_problem(page)
    page.page.select_option("#unit-distance_unit", "km")
    send(page)
    body = rows_field(page.posts[-1])
    print(f"RECORD N17: tags {tags(page) if page.page.is_visible('.map-file') else 'gone'}; shapes sent "
          f"{[x['headers'] for x in body.get('shapes', [])]}; mappings saved for "
          f"{[m['headers'] for m in body.get('mappings', [])]}; left out {body.get('left_out')}")
    assert [r["kind"] for r in staged_rows(served.user_id)] == ["cardio_entry"]


# ---------------------------------------------------------------- the person's own exercises on the page

def test_an_unknown_timed_exercise_with_and_without_a_weight_previews_or_makes_nothing(page, served):
    """N6: Weighted Plank, not on Spotter's list, has a timed set with no weight and a timed set at 10 kg. The
    preview is made, or it is refused with nothing made on the account."""
    pick(page, "workouts.csv", hevy({"exercise_title": "Weighted Plank", "duration_seconds": 60},
                                    {"exercise_title": "Weighted Plank", "weight_kg": 10, "duration_seconds": 45}))
    with page.page.expect_navigation():
        page.page.click("#import-go")
    staged_ok = "batch=" in page.page.url
    made = own_of(served.user_id)
    said = page.page.inner_text("main")[:400]
    assert staged_ok or made == {}, f"the preview was refused ({said!r}) and left {sorted(made)} made: " + \
        json.dumps({n: (e["kind"], e["records"]) for n, e in made.items()})


# ---------------------------------------------------------------- units, dates and times

@pytest.mark.parametrize("order", ["workouts first", "measurements first"])
def test_one_zip_of_kg_lifts_and_lb_weigh_ins_reads_each_in_its_own_unit(page, served, order):
    """A8: Hevy's workouts in kg and its measurements in lb, in one zip. Each file's weights are read in the unit its
    header names, in either order. The page sends each number as written with its file's unit, and the server converts
    it once (the owner's ruling of 2026-12-20): the bench is stored at 100 kg and the weigh-in at 80 kg, from 176.4 lb
    as written."""
    workouts = ("workouts.csv", hevy({"exercise_title": "Bench Press (Barbell)", "weight_kg": 100, "reps": 5}))
    measured = ("measurements.csv", b'date,weight_lbs,fat_percent\n"11 Dec 2026, 07:00",176.4,18\n')
    pair = [workouts, measured] if order == "workouts first" else [measured, workouts]
    pick(page, "hevy.zip", zipped(dict(pair)), "application/zip")
    send(page)
    body = rows_field(page.posts[-1])

    def unit(*levels):  # the unit a number is sent in: the send's, then its row's, then its set's own
        return {k: v for level in levels for k, v in (level or {}).items()}["weight_unit"]
    bench = [(x["weight"], unit(body["units"], r.get("units"), x.get("units")))
             for r in body["rows"] if r["kind"] == "lift_session" for x in r["sets"]]
    weighed = [(r["weight"], unit(body["units"], r.get("units"))) for r in body["rows"] if r["kind"] == "bodyweight"]
    assert [(float(v), u) for v, u in bench] == [(100.0, "kg")] and weighed == [("176.4", "lb")], (bench, weighed)
    confirm(page)
    stored_sets = [(name, kg) for _, _, name, _, kg, *_ in every_set(served.user_id)]
    assert stored_sets == [("Bench Press", 100.0)], stored_sets
    with db.new_session() as s:
        readings = [tuple(r) for r in s.execute(select(store.Weight.kg, store.Weight.original_value,
                                                       store.Weight.original_unit)
                                                .where(store.Weight.user_id == served.user_id))]
    assert len(readings) == 1 and readings[0][1:] == ("176.4", "lb") and round(readings[0][0], 2) == 80.01, readings


def test_two_weigh_ins_with_local_times_on_one_day_keep_their_times(page, served):
    """A17, N20: a morning and an evening weigh-in, times as written in the person's own time. Each is sent with its
    time, so the two stay apart and in order."""
    pick(page, "weights.csv", b"date,weight_kg\n2026-12-10 07:00,80.2\n2026-12-10 21:00,80.9\n")
    send(page)
    dates = [r["date"] for r in rows_field(page.posts[-1])["rows"]]
    assert any("07:00" in d for d in dates) and any("21:00" in d for d in dates), f"the rows were sent dated {dates}"


def test_a_semicolon_file_with_decimal_commas_is_read_or_refused_in_words(page, served):
    """N20: a semicolon file writes 80,5. The weigh-in is read as 80.5 kg, or the preview says why it was refused;
    never written as another number and never dropped unsaid."""
    pick(page, "weights.csv", b"date;weight_kg\n2026-12-10;80,5\n")
    batch = send(page)
    view = import_file.view(served.user_id, batch)
    groups = {g["key"]: g for g in view["groups"]}
    read = view["writes"] == 1 and view["weigh_ins"]["lowest"] == "80.5 kg"
    said = groups["invalid"]["rows"] == 1 and any("80,5" in e for e in groups["invalid"]["examples"])
    assert read or said, (view["writes"], view.get("weigh_ins"), groups["invalid"])


def test_a_two_digit_year_is_read_when_the_rows_make_the_order_certain_and_the_page_says_how(page, served):
    """N20: dates written 14/12/26. The owner's rule: a 2-digit year is read when the file's rows make the order
    certain, and the page shows how it read it. 14 is no month, so the date is day first: the page says the format
    it chose and how the year is read, and the row is staged as 2026-12-14."""
    pick(page, "weights.csv", b"date,weight_kg\n14/12/26,80.5\n")
    shown = page.page.inner_text("#import-map")
    assert page.page.locator("#format-0 option:checked").inner_text() == "29/04/26, the year read as 2026"
    assert "do not read in that format" not in shown
    assert "The years are written with 2 digits: each is read as 20 and those digits, so 26 is 2026." in shown
    send(page)
    assert [(r["kind"], r["date"]) for r in staged_rows(served.user_id)] == [("bodyweight", "2026-12-14")]


def test_a_two_digit_year_whose_order_cannot_be_told_is_asked_and_nothing_is_sent(page, served):
    """N20: dates written 05/06/26 and 07/08/26 read day first and month first, and give other days each way. The
    page asks how they are written, and nothing is sent until the person says."""
    pick(page, "weights.csv", b"date,weight_kg\n05/06/26,80.5\n07/08/26,80.4\n")
    assert page.page.locator("#format-0 option:checked").inner_text() == "Choose"
    assert "These dates could be day first (29/04) or month first (04/29), and they give other days each way." in \
        page.page.inner_text("#import-map")
    page.page.click("#import-go")
    assert "Choose how the dates of weights.csv are written first." in page.page.inner_text("#import-map-problem")
    assert page.posts == []


def test_one_local_day_is_never_split_across_two_date_ranges(page, served):
    """A16, N12: a Strava file of 2,001 runs, times in UTC, for a person in Kolkata, is sent in date ranges. Two runs
    on one Kolkata day (00:30 and 10:30 there, two UTC days) are in one range: the second range never finds its own
    first range's run holding that day."""
    ok(services.update_settings(served.user_id, {"time_zone": "Asia/Kolkata"}, "web"))
    page.page.goto(f"{served.base_url}/settings/import")  # the page reads the account's zone as it loads

    def stamp(at):
        return f"{at:%b} {at.day}, {at.year}, {(at.hour % 12) or 12}:{at:%M:%S} {'AM' if at.hour < 12 else 'PM'}"

    times = [datetime(2026, 5, 31, 12, tzinfo=timezone.utc) - timedelta(days=k) for k in range(1999)][::-1]
    times += [datetime(2026, 6, 1, 19, tzinfo=timezone.utc), datetime(2026, 6, 2, 5, tzinfo=timezone.utc)]
    lines = [f'{9000000000 + k},"{stamp(at)}",Run {k},Run,1800,5.0' for k, at in enumerate(times)]
    lines[-1] = lines[-1].replace(",1800,5.0", ",2400,6.5")  # the day's second run is not the first one again
    data = (STRAVA + "\n".join(lines) + "\n").encode()

    def ranges():
        pick(page, "activities.csv", data)
        page.page.select_option("#unit-distance_unit", "km")
        page.page.click("#import-go")
        page.page.wait_for_selector("#import-ranges button")
        return page.page.locator("#import-ranges button")

    buttons = ranges()
    offered = buttons.all_inner_texts()
    with page.page.expect_navigation(timeout=120_000):
        buttons.nth(0).click()
    ok(yes(served.user_id, int(page.page.url.split("batch=")[1].split("&")[0])))
    page.page.goto(f"{served.base_url}/settings/import")
    buttons = ranges()
    with page.page.expect_navigation(timeout=120_000):
        buttons.nth(len(offered) - 1).click()
    view = import_file.view(served.user_id, int(page.page.url.split("batch=")[1].split("&")[0]))
    groups = {g["key"]: g for g in view["groups"]}
    sent = [sorted(r["date"] for r in rows_field(body)["rows"])[-2:] for body in page.posts]
    print(f"RECORD A16: ranges offered {offered}; the last dates each range sent {sent}; the last range previews "
          f"{ {k: g['rows'] for k, g in groups.items()} }")
    day = {"2026-06-01T19:00:00Z", "2026-06-02T05:00:00Z"}  # 00:30 and 10:30 on 2 June in Kolkata
    last = {r["date"] for r in rows_field(page.posts[-1])["rows"]}
    earlier = {r["date"] for body in page.posts[:-1] for r in rows_field(body)["rows"]}
    assert groups["held"]["rows"] == 0 and day <= last and not day & earlier, (
        f"ranges offered {offered}; the last range previews as "
        f"{ {k: g['rows'] for k, g in groups.items() if g['rows']} }: {groups['held']['examples']}; the Kolkata day's "
        f"runs sent in the last range: {sorted(day & last)}, in an earlier one: {sorted(day & earlier)}")


# ---------------------------------------------------------------- what is sent, and what is kept

def test_a_headerless_file_with_remembering_off_sends_no_value_as_a_column_name(page, served):
    """A19: a file with no header row: its first record is read as the column names. With Remember this mapping
    off, nothing of the file is kept, and no value of it leaves as a column name."""
    pick(page, "weights.csv", b"2026-12-10,80.5\n2026-12-11,80.4\n")
    page.page.select_option("#field-0-0", "date")
    page.page.select_option("#field-0-1", "weight")
    page.page.uncheck("#remember-0")
    page.page.select_option("#unit-weight_unit", "kg")
    send(page)
    body = rows_field(page.posts[-1])
    kept = json.dumps({"shapes": body.get("shapes", []), "mappings": body.get("mappings", [])})
    assert "80.5" not in kept and "2026-12-10" not in kept, f"sent besides the rows: {kept}"


@pytest.mark.parametrize("metric, unit, amount, kind, misread", [
    ("Water", "L", "2.5", "water_ml", 2.5),
    ("Sleep", "min", "480", "sleep_hours", 480.0),
    ("Waist-to-Hip Ratio", "ratio", "0.85", "waist", 0.85),
    ("Weight Goal", "kg", "70", "bodyweight", 70.0),
], ids=["water in litres", "sleep in minutes", "a waist-to-hip ratio", "a weight goal"])
def test_a_cronometer_biometric_is_never_recorded_as_another_measure_or_unit(page, served, metric, unit, amount,
                                                                             kind, misread):
    """A18, N9: Cronometer's biometrics file names a metric and its unit on each row. A metric in a unit Spotter's
    field does not take, or a metric that is not the one Spotter keeps, is never recorded as that number."""
    text = f'Day,Group,Metric,Unit,Amount\n2026-12-14,"Uncategorized","Weight",kg,79.8\n' \
           f'2026-12-14,"Uncategorized","{metric}",{unit},{amount}\n'
    pick(page, "biometrics.csv", text.encode())
    page.page.select_option("#unit-length_unit", "cm")
    batch = send(page)
    ok(yes(served.user_id, batch))
    uid = served.user_id
    with db.new_session() as s:
        if kind == "bodyweight":
            values = [float(w.kg) for w in s.scalars(select(store.Weight).where(store.Weight.user_id == uid))]
        else:
            E = measure_store.Event
            values = [float(e.value) for e in s.scalars(select(E).where(E.user_id == uid, E.kind == kind))]
    assert misread not in values, f"{metric} {amount} {unit} was recorded as {kind} {misread}: {values}"


@pytest.mark.parametrize("meal", ["constructor", "toString"])
def test_a_meal_named_like_a_javascript_property_is_asked_about_like_any_other(page, served, meal):
    """N22: a food file's meal column holds a word that is also a property every JavaScript object has. The page asks
    where it goes as it asks for any meal it does not know, and every food entry is sent with one of Spotter's
    meals."""
    pick(page, "food.csv", f"date,meal,description,kcal\n2026-12-10,{meal},Rice,300\n2026-12-10,lunch,Dal,200\n"
         .encode())
    asked = page.page.locator(".map-meals th label").all_inner_texts()
    for k in range(len(asked)):
        page.page.select_option(f"#meal-{k}", "dinner")
    send(page)
    sent = [e.get("meal") for r in rows_field(page.posts[-1])["rows"] for e in r.get("entries", [])]
    assert meal in asked and all(m in MEALS for m in sent), f"asked about {asked}; the entries were sent with {sent}"
