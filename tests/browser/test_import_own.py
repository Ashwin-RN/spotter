"""The import page's three choices for a name not on Spotter's list (Stage 9, package PX-B), in Chromium: keep it as
the person's own exercise (the default, with what a set records and an optional link), say it is a Spotter
exercise (kept as the person's own name for it), or leave its rows out; a column with no Spotter field kept as a
note on the entry, cut to 2,000 characters and said; and a Spotter export's own exercises and own names read back
into a fresh account. What the server made and staged is read back from the database."""

import json

from sqlalchemy import select

from app import db, import_store, services
from app.services import exercises_own, export

from .test_import_page import (FIXTURES, OWN, every_set, names_shown, ok, pick, pick_file, send, staged_rows, tags,
                               zipped)

HEVY = FIXTURES / "hevy_workouts.csv"


def own_of(user_id: int) -> dict[str, dict]:
    return {e["name"]: e for e in exercises_own.listing(user_id)["exercises"]}


def names_of(user_id: int) -> dict[str, str]:
    return {n["words"]: n["exercise"] for n in exercises_own.listing(user_id)["names"]}


def lift_sets(user_id: int) -> list[tuple[str, str, int]]:
    return [(x["exercise"], x["weight"], x["reps"]) for r in staged_rows(user_id) if r["kind"] == "lift_session"
            for x in r["sets"]]


def test_a_name_not_on_the_list_is_kept_as_the_persons_own_by_default_and_a_listed_one_is_read(page, served):
    """Hevy's Squat (Machine) is no Spotter lift: kept as the person's own, its closest offered and never chosen;
    Bench Press (Barbell) is read as Bench Press. The person links Squat (Machine) to Hack Squat; the preview made it,
    and the yes publishes its sets under it."""
    pick_file(page, HEVY)
    shown = names_shown(page)
    squat = shown["Squat (Machine)"]
    assert squat["chosen"] == OWN and "Hack Squat" in squat["offered"] and "-" in squat["offered"]
    assert "Closest: Hack Squat" in squat["says"]
    assert shown["Bench Press (Barbell)"]["chosen"] == "Bench Press"
    assert page.page.input_value("#name-0-records") == "reps"  # weight and reps columns: a set of reps
    page.page.select_option("#name-0-link", "Hack Squat")
    page.page.get_by_label("Cycling", exact=True).select_option("Stationary Bike")
    page.page.select_option("#unit-weight_unit", "lb")
    batch = send(page)
    mine = own_of(served.user_id)
    assert set(mine) == {"Squat (Machine)"}
    assert (mine["Squat (Machine)"]["kind"], mine["Squat (Machine)"]["records"],
            mine["Squat (Machine)"]["linked_to"]) == ("lift", "reps", "Hack Squat")
    assert {x[0] for x in lift_sets(served.user_id)} == {"Squat (Machine)", "Bench Press", "Pull-Up"}
    made = page.page.locator("ul.import-own li").all_inner_texts()
    assert made == ["Made Squat (Machine), your own lift, recording weight and reps, a kind of Hack Squat.",
                    "1 of the file's names is kept as your own name for the exercise you chose: the next file and the "
                    "chat read it that way."], made
    assert import_file_view_ok(served.user_id, batch)
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    assert "Imported" in page.page.inner_text("main")
    names = {row[2] for row in every_set(served.user_id)}
    assert "Squat (Machine)" in names and "Hack Squat" not in names
    assert names_of(served.user_id) == {"Cycling": "Stationary Bike"}  # the Spotter exercise chosen, kept as theirs


def import_file_view_ok(user_id: int, batch: int) -> bool:
    from app.services import import_file
    view = import_file.view(user_id, batch)
    return view is not None and view["own"] and not view.get("notes_cut")


def test_it_is_this_spotter_exercise_keeps_the_name_as_the_persons_and_makes_nothing(page, served):
    pick_file(page, HEVY)
    page.page.get_by_label("Squat (Machine)", exact=True).select_option("Hack Squat")
    page.page.get_by_label("Cycling", exact=True).select_option("-")
    page.page.select_option("#unit-weight_unit", "lb")
    send(page)
    assert own_of(served.user_id) == {}
    assert names_of(served.user_id) == {"Squat (Machine)": "Hack Squat"}
    assert "Hack Squat" in [x[0] for x in lift_sets(served.user_id)]
    assert not [x for x in lift_sets(served.user_id) if x[0] == "Squat (Machine)"]
    said = page.page.locator("ul.import-own li").all_inner_texts()
    assert said == ["1 of the file's names is kept as your own name for the exercise you chose: the next file and "
                    "the chat read it that way."], said


def test_leave_these_rows_out_makes_nothing_and_keeps_no_name(page, served):
    pick_file(page, HEVY)
    page.page.get_by_label("Squat (Machine)", exact=True).select_option("-")
    page.page.get_by_label("Cycling", exact=True).select_option("-")
    page.page.select_option("#unit-weight_unit", "lb")
    send(page)
    assert own_of(served.user_id) == {} and names_of(served.user_id) == {}
    assert not [x for x in lift_sets(served.user_id) if "Squat" in x[0]]


def test_a_name_kept_as_own_with_a_time_records_a_hold_and_its_link_is_the_persons(page, served):
    lines = ["date,exercise,weight,seconds", "2026-12-10,Zorbo Wall Hold,0,45", "2026-12-10,Zorbo Wall Hold,10,30"]
    pick(page, "holds.csv", ("\n".join(lines) + "\n").encode())
    page.page.select_option("#kind-0", "lift")
    for col, field in enumerate(["date", "exercise", "weight", "seconds"]):
        page.page.select_option(f"#field-0-{col}", field)
    shown = names_shown(page)
    assert shown["Zorbo Wall Hold"]["chosen"] == OWN
    page.page.select_option("#name-0-records", "time")
    if page.page.locator("#unit-weight_unit").count():
        page.page.select_option("#unit-weight_unit", "kg")
    send(page)
    assert own_of(served.user_id)["Zorbo Wall Hold"]["records"] == "time"


def hevy_with_notes(note: str) -> bytes:
    head = ('"title","start_time","end_time","description","exercise_title","superset_id","exercise_notes",'
            '"set_index","set_type","weight_kg","reps","distance_km","duration_seconds","rpe"')
    rows = [f'"Push Day","10 Dec 2026, 07:05","10 Dec 2026, 08:00","","Bench Press (Barbell)",,"{note}",0,"normal",'
            '135,5,,,8',
            f'"Push Day","10 Dec 2026, 07:05","10 Dec 2026, 08:00","","Bench Press (Barbell)",,"{note}",1,"normal",'
            '137.5,5,,,9']
    return ("\n".join([head, *rows]) + "\n").encode()


def test_hevy_columns_with_no_field_are_kept_as_a_note_on_the_entry_labelled_by_column(page, served):
    pick(page, "workouts.csv", hevy_with_notes("Slow tempo"))
    assert tags(page) == ["Hevy: recognised"]
    # exercise_notes: no Spotter field, kept as a note by default. superset_id and rpe are details of their set
    for col, field in ((5, "superset"), (6, "keep_note"), (13, "rpe")):
        assert page.page.input_value(f"#field-0-{col}") == field, col
    page.page.select_option("#unit-weight_unit", "lb")
    send(page)
    session = next(r for r in staged_rows(served.user_id) if r["kind"] == "lift_session")
    # each kept column by its name and the exercise as the file writes it; one value for every set said once
    assert session["notes"] == "exercise_notes, Bench Press (Barbell): Slow tempo", session["notes"]
    assert [x["reps_left"] for x in session["sets"]] == [2, 1]
    assert page.page.locator(".import-preview .warn-line, main .warn-line").filter(has_text="ran past").count() == 0


def test_a_note_past_2000_characters_is_cut_and_the_preview_says_so(page, served):
    pick(page, "workouts.csv", hevy_with_notes("x" * 2100))
    page.page.select_option("#unit-weight_unit", "lb")
    send(page)
    session = next(r for r in staged_rows(served.user_id) if r["kind"] == "lift_session")
    assert len(session["notes"]) == 2000
    said = page.page.inner_text("main")
    assert "1 entry ran past 2,000 characters of notes with the columns kept as notes" in said, said[-1500:]


def test_a_spotter_export_brings_back_its_own_exercises_and_names_as_the_persons_own(page, served, make_user):
    """An account with an own lift (records reps, linked to Sled Push), an own hold, and two own names is exported;
    the zip is read back through the page into a fresh account: each own exercise is offered as "Keep as my own
    exercise" with its kind, records and link, each own name under it, and every set comes back under them. No id,
    revision or account of the file's is sent."""
    them = make_user(time_zone="UTC").id
    ok(exercises_own.create(them, "Zorbo Sled Drive", "reps", "Sled Push", "web"))
    ok(exercises_own.create(them, "Zorbo Wall Hold", "time", None, "web"))
    ok(exercises_own.alias(them, "zsd", "Zorbo Sled Drive", "web"))
    ok(exercises_own.alias(them, "big squat", "Back Squat", "web"))
    ok(services.log_lifts(them, {"date": "2026-12-10", "new_session": True, "sets": [
        {"exercise": "Zorbo Sled Drive", "exact": True, "weight_kg": 80, "reps": 6},
        {"exercise": "Zorbo Wall Hold", "exact": True, "weight_kg": 0, "time_s": 40},
        {"exercise": "Back Squat", "exact": True, "weight_kg": 100, "reps": 5}]}, "web"))
    files = ok(export.export_data(them))["files"]
    assert "own_exercises.csv" in files
    pick(page, "spotter-export.zip", zipped({n: v.encode("utf-8") if isinstance(v, str) else v
                                             for n, v in files.items()}), "application/zip")
    assert set(tags(page)) == {"Spotter: recognised"}
    shown = names_shown(page)
    assert {n: r["chosen"] for n, r in shown.items()} == {"Zorbo Sled Drive": OWN, "Zorbo Wall Hold": OWN}
    assert all(r["says"].startswith("One of your own exercises in the file") for r in shown.values())
    sled = page.page.locator("tr[data-name='Zorbo Sled Drive']")
    assert sled.locator("select[id$='-records']").input_value() == "reps"
    assert sled.locator("select[id$='-link']").input_value() == "Sled Push"
    hold = page.page.locator("tr[data-name='Zorbo Wall Hold']")
    assert hold.locator("select[id$='-records']").input_value() == "time"
    aliases = page.page.locator("#import-names-step tr[data-alias]")
    assert sorted(aliases.locator("th label").all_inner_texts()) == ["big squat", "zsd"]
    send(page)
    mine = own_of(served.user_id)
    assert {n: (e["kind"], e["records"], e["linked_to"]) for n, e in mine.items()} == {
        "Zorbo Sled Drive": ("lift", "reps", "Sled Push"), "Zorbo Wall Hold": ("lift", "time", None)}
    assert names_of(served.user_id) == {"zsd": "Zorbo Sled Drive", "big squat": "Back Squat"}
    theirs = own_of(them)
    assert {e["id"] for e in mine.values()}.isdisjoint({e["id"] for e in theirs.values()})
    sent = rows_field(page.posts[0])  # the file's own exercises go as name, kind, records and link: nothing else
    assert sorted(sent["own"], key=lambda x: x["name"]) == [
        {"name": "Zorbo Sled Drive", "kind": "lift", "records": "reps", "linked_to": "Sled Push"},
        {"name": "Zorbo Wall Hold", "kind": "lift", "records": "time", "linked_to": None}]
    assert sorted(sent["aliases"], key=lambda x: x["words"]) == [
        {"words": "big squat", "exercise": "Back Squat"}, {"words": "zsd", "exercise": "Zorbo Sled Drive"}]
    assert not [r for r in sent["rows"] if "user_id" in r or "revision" in r]
    with page.page.expect_navigation():
        page.page.click("button[value=confirm]")
    assert "Imported" in page.page.inner_text("main")
    assert every_set(served.user_id) == every_set(them) and len(every_set(them)) == 3


def rows_field(body: bytes) -> dict:
    """The page's one post, multipart: its rows field as JSON."""
    head = b'name="rows"\r\n\r\n'
    start = body.index(head) + len(head)
    return json.loads(body[start:body.index(b"\r\n--", start)].decode("utf-8"))


def test_an_own_exercise_of_another_account_is_never_read_for_this_one(page, served, make_user):
    """Another person's own lift of the same name as a file's: this account is still offered to keep it as its own,
    and the made exercise is this account's."""
    them = make_user(time_zone="UTC").id
    ok(exercises_own.create(them, "Squat (Machine)", "reps", None, "web"))
    pick_file(page, HEVY)
    assert names_shown(page)["Squat (Machine)"]["chosen"] == OWN
    page.page.get_by_label("Cycling", exact=True).select_option("-")
    page.page.select_option("#unit-weight_unit", "lb")
    send(page)
    mine, theirs = own_of(served.user_id), own_of(them)
    assert mine["Squat (Machine)"]["id"] != theirs["Squat (Machine)"]["id"]


def test_the_page_data_names_the_persons_own_exercises_and_no_one_elses(served, make_user):
    from app.services import import_file
    them = make_user(time_zone="UTC").id
    ok(exercises_own.create(them, "Zorbo Theirs", "reps", None, "web"))
    ok(exercises_own.create(served.user_id, "Zorbo Mine", "reps", None, "web"))
    text = json.dumps(import_file.page_data(served.user_id))
    assert "Zorbo Mine" in text and "Zorbo Theirs" not in text
    with db.new_session() as s:
        assert s.scalars(select(import_store.Mapping)).all() == []


def test_the_muscles_of_an_own_exercise_are_said_to_stay_in_the_file(page, served, make_user):
    """What a lift of theirs works is in their export and is not read back, so the page says so before anything is imported. An
    export with no muscles in it says nothing of them."""
    said = "Not imported: the muscles of your own exercises."
    them = make_user(time_zone="UTC").id
    lift = ok(exercises_own.create(them, "Zorbo Fly", "reps", None, "web"))["exercise"]["id"]

    def shown() -> str:
        files = ok(export.export_data(them))["files"]
        pick(page, "spotter-export.zip", zipped({n: v.encode("utf-8") if isinstance(v, str) else v for n, v in files.items()}),
             "application/zip")
        return page.page.inner_text("main")
    assert "Your own exercises and your own names for exercises: 1 exercise" in (text := shown()) and said not in text
    ok(exercises_own.set_muscles(them, lift, ["chest"], ["shoulders"], "said", "web"))
    page.page.reload()
    assert shown().count(said) == 1
