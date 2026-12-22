"""Notes on every entry, T9: the export on the folded surface gives each entry's note, in the file and the column the
README names, whatever the note holds; every other surface, and the legacy export, writes no such column. Synthetic
data only; SQLite files of the test's own; no network."""

import csv
import io

import pytest

from app import services
from app.services import export
from tests.test_notes_entries import climb, edit, eat, log_waist, log_water, log_weight
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

NOTED = ("bodyweight.csv", "food_entries.csv", "measurement_events.csv", "climb_metadata.csv")
ALWAYS = ("lift_sessions.csv", "cardio_entries.csv")
MEASUREMENTS = ["id", "date", "kind", "value", "unit", "logged_by", "created_at", "updated_at", "deleted_at"]
# What a cell must carry as written: a spreadsheet's formula marks, an apostrophe, quotes and commas, line ends, an
# emoji of several code points, right-to-left text, and the longest note there is.
TEXTS = ("slept badly", "=1+1", "@x", "+3 kg", "-2 kg", "'quoted'", 'said "ok", then left', "line one\nline two",
         "\U0001F469\U0001F3FD\u200D\U0001F4BB done", "\u05D9\u05E9\u05E0\u05EA\u05D9 \u05E8\u05E2", "x" * 2000)


def table(text: str) -> tuple[list[str], list[dict]]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff"), newline=""))
    rows = list(reader)
    return reader.fieldnames, rows


def files(uid, **how) -> dict:
    return ok(export.export_data(uid, **how))["files"]


def as_read(cell: str) -> str:
    """A cell of the folded export as the import page reads it: one apostrophe off a text that starts with one."""
    return cell[1:] if cell.startswith("'") else cell


def every_kind(uid, note: str) -> None:
    """One entry of each kind of the export that takes a note, each with this one."""
    ok(log_weight(uid, notes=note, allow_repeat=True))
    ok(log_waist(uid, notes=note, allow_repeat=True))
    ok(eat(uid, {"description": "Rice", "kcal": 500, "meal": "lunch", "notes": note}, allow_repeat=True))
    ok(edit(uid, "climb", climb(uid), notes=note))
    ok(services.log_lifts(uid, {"new_session": True, "notes": note, "sets": [
        {"exercise": "Back Squat", "exact": True, "weight_kg": 100, "reps": 5}]}, "web"))
    ok(services.log_cardio(uid, {"exercise": "Treadmill Walk", "minutes": 30, "notes": note}, "web"))


def test_the_notes_column_is_last_on_every_folded_export_with_a_note_or_without(person):
    empty = files(person)
    for name in NOTED:
        header, rows = table(empty[name])
        assert header[-1] == "notes" and header.count("notes") == 1 and rows == [], name
    assert table(empty["measurements.csv"])[0] == MEASUREMENTS
    ok(log_weight(person))
    ok(log_waist(person))
    ok(eat(person, {"description": "Rice", "kcal": 500, "meal": "lunch"}))
    climb(person)
    plain = files(person)
    for name in NOTED:
        header, rows = table(plain[name])
        assert header == table(empty[name])[0] and [r["notes"] for r in rows] == [""], name


@pytest.mark.parametrize("note", TEXTS, ids=lambda t: ascii(t[:12]))
def test_a_note_of_any_text_is_exported_on_every_kind_and_reads_back_as_written(person, note):
    every_kind(person, note)
    out = files(person)
    for name in (*NOTED, *ALWAYS):
        _, rows = table(out[name])
        assert [as_read(r["notes"]) for r in rows] == [note], name
        assert not any(r["notes"][:1] in "=+-@" for r in rows), name  # no cell runs as a formula


def test_a_day_of_water_gives_each_part_its_own_note_and_the_days_file_none(person):
    for ml, note in ((250, "before the run"), (500, None), (300, "after")):
        ok(log_water(person, ml, **({"notes": note} if note else {}), allow_repeat=True))
    out = files(person)
    assert [(r["value"], r["notes"]) for r in table(out["measurement_events.csv"])[1]] == [
        ("250", "before the run"), ("500", ""), ("300", "after")]
    header, rows = table(out["measurements.csv"])
    assert header == MEASUREMENTS and [r["value"] for r in rows] == ["1050"]
    assert "before the run" not in out["measurements.csv"]


def test_a_deleted_entrys_note_is_exported_with_it(person):
    entry = ok(log_weight(person, notes="travel scale"))["id"]
    ok(services.delete_entry(person, "bodyweight", entry))
    [row] = table(files(person)["bodyweight.csv"])[1]
    assert row["deleted_at"] and row["notes"] == "travel scale"


def test_the_readme_says_where_each_note_is(person):
    readme = " ".join(files(person)["README.txt"].split())
    assert "An entry's note is in the notes column of its file, blank when it has none: " in readme
    for name in (*NOTED, *ALWAYS):
        assert name in readme.split("An entry's note is", 1)[1], name
    assert "A measurement's note is in measurement_events.csv: measurements.csv has one row a day and gives none." in readme


def test_the_legacy_export_has_no_such_column_and_its_readme_is_the_old_one(person):
    every_kind(person, "slept badly")
    old = files(person, legacy=True)
    assert old["README.txt"] == export.README and "slept badly" not in "".join(
        t for n, t in old.items() if isinstance(t, str) and n != "athlete_context.json")
    for name in ("bodyweight.csv", "food_entries.csv"):
        assert "notes" not in table(old[name])[0], name


@pytest.mark.parametrize("mixed", sorted(MIXED), indirect=True)
def test_a_surface_not_folded_has_no_such_column_and_no_such_line(mixed):
    _, _, uid = mixed
    ok(services.update_settings(uid, {"time_zone": "UTC"}, "web"))
    ok(log_weight(uid))
    ok(log_waist(uid))
    out = files(uid)
    for name in NOTED:
        if name in out:
            assert "notes" not in table(out[name])[0], name
    assert "An entry's note" not in out["README.txt"]
