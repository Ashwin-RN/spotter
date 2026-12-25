"""The owner's rulings of 2026-12-20 on Stage 9, as the import page carries them in a real browser: each file's numbers
are sent as written, with the unit chosen for that file, and converted once on the server; the page reads a file's
times in the account's time zone, never the device's; a file left out is never recorded as a shape and saves no
mapping; and a Spotter export's text comes back exactly as written, whatever apostrophes it starts with."""

from sqlalchemy import select

from app import db, fitness_store, services
from app.services import export, import_file

from .test_import_own import rows_field
from .test_import_page import ok, pick, send, zipped
from .test_stage9_probes import STRAVA, confirm, hevy, zip_of


def test_a_zip_of_kg_lifts_and_lb_weigh_ins_sends_each_files_numbers_as_written(page, served):
    """Hevy's workouts in kg and its measurements in lb, in one zip: the send carries 100 and 176.4 as the files
    write them, each with its own file's unit, and the preview reads 100 kg and 80.01 kg (176.4 lb, converted once)."""
    files = {"workouts.csv": hevy({"exercise_title": "Bench Press (Barbell)", "weight_kg": 100, "reps": 5}),
             "measurements.csv": b'date,weight_lbs,fat_percent\n"11 Dec 2026, 07:00",176.4,18\n'}
    pick(page, "hevy.zip", zipped(files), "application/zip")
    batch = send(page)
    body = rows_field(page.posts[-1])

    def unit(*named):
        return next(u["weight_unit"] for u in (*named, body["units"]) if u and "weight_unit" in u)
    lifts = [(x["weight"], unit(x.get("units"), r.get("units"))) for r in body["rows"] if r["kind"] == "lift_session"
             for x in r["sets"]]
    weighed = [(r["weight"], unit(r.get("units"))) for r in body["rows"] if r["kind"] == "bodyweight"]
    assert lifts == [("100", "kg")] and weighed == [("176.4", "lb")], (lifts, weighed, body["units"])
    view = import_file.view(served.user_id, batch)
    assert view["weigh_ins"]["lowest"] == "80.01 kg", view["weigh_ins"]
    assert "weights in kg and lb" in view["units"], view["units"]


def test_the_page_reads_a_files_local_times_in_the_accounts_zone_not_the_devices(chromium, served):
    """The account is in Kolkata and the device in New York. A weigh-in written 2026-12-10 07:00 is sent at 07:00 in
    Kolkata (+05:30), never at the device's offset."""
    ok(services.update_settings(served.user_id, {"time_zone": "Asia/Kolkata"}, "web"))
    context = chromium.new_context(viewport={"width": 1280, "height": 900}, timezone_id="America/New_York")
    try:
        context.add_cookies([{"name": "spotter_session", "value": served.cookie, "url": served.base_url}])
        tab = context.new_page()
        assert tab.evaluate("Intl.DateTimeFormat().resolvedOptions().timeZone") == "America/New_York"
        posts = []
        tab.on("request", lambda req: posts.append(req.post_data_buffer or b"") if req.method == "POST" else None)
        tab.goto(f"{served.base_url}/settings/import")
        tab.wait_for_selector("#import-file:not([hidden])")
        tab.set_input_files("#import-pick", files=[{"name": "weights.csv", "mimeType": "text/csv",
                                                    "buffer": b"date,weight_kg\n2026-12-10 07:00,80.2\n"}])
        tab.wait_for_selector("#import-map:not([hidden])")
        with tab.expect_navigation():
            tab.click("#import-go")
        assert "batch=" in tab.url, tab.inner_text("main")[:600]
    finally:
        context.close()
    sent = [r["date"] for r in rows_field(posts[-1])["rows"]]
    assert sent == ["2026-12-10T07:00:00+05:30"], sent


def test_a_followers_file_in_a_strava_zip_is_never_a_shape_and_saves_no_mapping(page, served):
    """followers.csv beside Strava's activities.csv is left out: the send records no shape of it and saves no mapping
    for it. The activities file Spotter knows is no unknown shape either."""
    files = {"activities.csv": (STRAVA + '9000000001,"Dec 10, 2026, 6:12:45 AM",Morning Run,Run,1830,5.02\n').encode(),
             "followers.csv": b"Athlete ID,First Name,Last Name,Date Followed\n77,Ada,Probe,2026-11-02\n"}
    pick(page, "export_12345.zip", zipped(files), "application/zip")
    page.page.select_option("#unit-distance_unit", "km")
    send(page)
    body = rows_field(page.posts[-1])
    assert [x["headers"] for x in body.get("shapes", [])] == []
    assert not [m for m in body.get("mappings", []) if "Athlete ID" in m.get("headers", [])], body.get("mappings")


def test_a_spotter_export_gives_back_text_that_starts_with_apostrophes_exactly(page, served, make_user):
    """Session notes =x, '=x, 'x and x', exported and read back into a fresh account, are each as written."""
    them = make_user(time_zone="UTC").id
    written = ["=x", "'=x", "'x", "x'"]
    for k, notes in enumerate(written):
        ok(services.log_lifts(them, {"date": f"2026-12-0{k + 1}", "new_session": True, "notes": notes, "sets": [
            {"exercise": "Back Squat", "exact": True, "weight_kg": 100, "reps": 5}]}, "web"))
    files = ok(export.export_data(them))["files"]
    pick(page, "spotter-export.zip", zip_of(files), "application/zip")
    send(page)
    confirm(page)
    Session = fitness_store.ActivitySession
    with db.new_session() as s:
        got = sorted(x.notes for x in s.scalars(select(Session).where(Session.user_id == served.user_id)))
    assert got == sorted(written), got
