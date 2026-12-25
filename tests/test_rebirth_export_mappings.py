"""Stage 9: the person's saved import mappings (import_mapping, migration 0030) go out in their export, on the folded
surface only, as import_mappings.csv: one row a saved mapping, in id order, the stored JSON as it is. The README names
it and the manifest counts it. Another person's mappings never appear. Off the folded surface, and in the legacy
export, there is no such file and the README does not name it. Synthetic data only; no network; the clock is frozen at
the neighbours' NOW."""

import csv
import io
import json
import zipfile
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app import db, import_store
from app.services import export
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_import_batch import weigh
from tests.test_rebirth_import_page import MAPPING, staged
from tests.test_rebirth_memory import ok, person, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

NAME = "import_mappings.csv"
COLUMNS = ["fingerprint", "shape", "mapping", "created_at", "used_at"]
# A second mapping, for a file of other columns: its own fingerprint, so it is saved beside MAPPING.
OTHER = {**MAPPING, "headers": ["Day", "Kg", "Note"], "shape": "mapped", "fields": ["date", "weight", "keep_note"],
         "units": {"weight_unit": "kg"}}


def read_csv(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def header_of(text: str) -> list[str]:
    return next(csv.reader(io.StringIO(text.lstrip("\ufeff"))))


def saved(uid) -> list:
    """The person's saved mappings, as stored, in id order."""
    with db.new_session() as s:
        return list(s.scalars(select(import_store.Mapping).where(import_store.Mapping.user_id == uid)
                              .order_by(import_store.Mapping.id)))


def with_mappings(uid, *mappings) -> None:
    """Each mapping saved by the page's own send, one file at a time."""
    for day, mapping in enumerate(mappings, start=10):
        staged(uid, weigh(f"2026-12-{day}", 80), units={"weight_unit": "lb"}, mappings=[mapping])


def put_row(uid) -> None:
    """A saved mapping written straight into the table, for a surface where the page writes none."""
    now = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
    with db.new_session() as s:
        s.add(import_store.Mapping(user_id=uid, fingerprint="f" * 64, shape="mapped", mapping='{"headers":["Day"]}',
                                   created_at=now, used_at=now))
        s.commit()


# ---------------------------------------------------------------- the file, on the folded surface

def test_the_export_carries_each_saved_mapping_with_its_json_intact(person):
    with_mappings(person, MAPPING, OTHER)
    stored = saved(person)
    assert len(stored) == 2
    out = ok(export.export_data(person))
    files, rows = out["files"], out["rows"]
    assert header_of(files[NAME]) == COLUMNS
    got = read_csv(files[NAME])
    assert [(r["fingerprint"], r["shape"], r["mapping"]) for r in got] == [
        (m.fingerprint, m.shape, m.mapping) for m in stored]
    assert [json.loads(r["mapping"])["headers"] for r in got] == [["Date", "Weight"], ["Day", "Kg", "Note"]]
    assert [(datetime.fromisoformat(r["created_at"]), datetime.fromisoformat(r["used_at"])) for r in got] == [
        (m.created_at, m.used_at) for m in stored]
    assert rows[NAME] == 2
    assert "user_id" not in files[NAME] and "account_id" not in header_of(files[NAME])


def test_the_file_comes_after_the_record_of_imports_and_the_manifest_counts_it(person):
    with_mappings(person, MAPPING, OTHER)
    files = ok(export.export_data(person))["files"]
    names = list(files)
    assert names.index("own_exercises.csv") < names.index("import_batches.csv") < names.index(NAME)
    assert names.index(NAME) == names.index("import_batches.csv") + 1 and names[-1] == "manifest.csv"
    listed = {m["file"]: m["rows"] for m in read_csv(files["manifest.csv"])}
    assert listed[NAME] == "2"


def test_the_readme_names_the_file_and_says_an_import_does_not_read_it_back(person):
    readme = ok(export.export_data(person))["files"]["README.txt"]
    assert NAME in readme
    said = " ".join(readme.split(NAME, 1)[1].split("manifest.csv", 1)[0].split())
    assert "import page" in said and "not read" in said
    assert readme.index("import_batches.csv") < readme.index(NAME) < readme.index("manifest.csv")


def test_the_streamed_export_writes_the_same_file(person, tmp_path):
    with_mappings(person, MAPPING, OTHER)
    whole = ok(export.export_data(person))
    sink = tmp_path / "out.zip"
    token = export.SINK.set(sink)
    try:
        streamed = ok(export.export_data(person))
    finally:
        export.SINK.reset(token)
    with zipfile.ZipFile(sink) as z:
        assert z.namelist() == list(whole["files"])
        assert z.read(NAME).decode("utf-8") == whole["files"][NAME]
    assert streamed["rows"][NAME] == 2


def test_an_account_with_no_mapping_gets_the_header_only_as_own_exercises_does(person):
    out = ok(export.export_data(person))
    files, rows = out["files"], out["rows"]
    assert files[NAME] == "\ufeff" + ",".join(COLUMNS) + "\r\n"
    assert files["own_exercises.csv"] == "\ufeff" + ",".join(export.OWN_COLUMNS) + "\r\n"  # the same way
    assert rows[NAME] == 0
    assert {m["file"]: m["rows"] for m in read_csv(files["manifest.csv"])}[NAME] == "0"


# ---------------------------------------------------------------- two people, held apart

def test_a_persons_export_carries_none_of_another_persons_mappings(person, make_user):
    other = make_user(time_zone="UTC").id
    with_mappings(person, MAPPING)
    with_mappings(other, OTHER)
    mine, theirs = saved(person), saved(other)
    assert len(mine) == 1 and len(theirs) == 1 and mine[0].fingerprint != theirs[0].fingerprint
    for uid, own, not_own, their_column in ((person, mine[0], theirs[0], "Kg"), (other, theirs[0], mine[0], "Weight")):
        text = ok(export.export_data(uid))["files"][NAME]
        assert [(r["fingerprint"], r["mapping"]) for r in read_csv(text)] == [(own.fingerprint, own.mapping)]
        assert not_own.fingerprint not in text and their_column not in text


# ---------------------------------------------------------------- nowhere else

def test_the_legacy_export_has_no_such_file_and_its_readme_does_not_name_it(person):
    with_mappings(person, MAPPING)
    files = ok(export.export_data(person, legacy=True))["files"]
    assert NAME not in files and NAME not in files["README.txt"]


@pytest.mark.old_side
def test_with_the_rebuild_off_there_is_no_such_file(make_user):
    uid = make_user().id
    put_row(uid)
    files = ok(export.export_data(uid))["files"]
    assert NAME not in files and NAME not in files["README.txt"] and "manifest.csv" not in files


@pytest.mark.parametrize("mixed", list(MIXED), indirect=True)
def test_off_the_folded_surface_there_is_no_such_file(mixed):
    _, _, uid = mixed
    put_row(uid)
    for legacy in (False, True):
        files = ok(export.export_data(uid, legacy=legacy))["files"]
        assert NAME not in files and NAME not in files["README.txt"], legacy
