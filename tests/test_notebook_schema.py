"""The notebook, the database: migration 0040 over written notes of every old sort, up, down and up again, what the way down
refuses, and the models against the migration. Synthetic data only; SQLite files of the test's own; no network."""
import json

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError

import app.main  # noqa: F401 - every model of the app, before the metadata is compared
from app.models import Base
from migrations import notebook_v1
from tests.conftest import alembic_config, new_database

NOW, FUTURE = "2026-12-22 08:00:00.000000", "2099-01-01 00:00:00.000000"
SECRET = "slept badly, knee sore"  # no refusal may hold any of it
# {a note's id: (its fields before 0040, what it is about after, how long it lasts, its kind)}: one of every old sort.
OLD = {
    1: (dict(kind="constraint", exercise="bench_press", family="bench_press"), ["lift:bench_press"], "until changed", "limit"),
    2: (dict(kind="constraint", family="bench_press", body_region="shoulders"), ["family:bench_press", "part:shoulders"],
        "until changed", "limit"),
    3: (dict(kind="intention", subject="aims", for_date="2027-02-01"), ["word:aims"], "until changed", "aim"),
    4: (dict(kind="fact", subject="body", body_region="knee"), ["part:knee", "word:body"], "until changed", "fact"),
    5: (dict(kind="fact", subject="food", until="2027-01-05"), ["figure:food"], "until day", "fact"),
    6: (dict(kind=None, subject="training"), ["figure:workouts"], "until changed", None),
    7: (dict(kind="fact", subject="life"), ["word:life"], "until changed", "fact"),
    8: (dict(kind="fact", subject="gaps"), ["word:gaps"], "until changed", "fact"),
    9: (dict(kind=None), ["word:general"], "passing", None),
    10: (dict(kind="fact", exercise="own:7"), ["lift:own:7"], "until changed", "fact"),
    11: (dict(kind="constraint", subject="food", deleted_at=NOW), ["figure:food"], "until changed", "limit"),
    12: (dict(kind="fact", until="2027-01-05"), ["word:general"], "until day", "fact"),
    13: (dict(kind="preference", subject="food"), ["figure:food"], "until changed", "fact"),
}
FIELDS = ("kind", "exercise", "family", "body_region", "subject", "for_date", "until", "deleted_at")


def insert(c, table: str, **values) -> None:
    names = ", ".join(f'"{name}"' for name in values)
    c.exec_driver_sql(f'INSERT INTO "{table}" ({names}) VALUES ({", ".join("?" * len(values))})', tuple(values.values()))


def note(c, note_id: int, **fields) -> None:
    insert(c, "memory_note", id=note_id, user_id=1, revision=1, text=SECRET, effective_on="2026-12-20", state="active",
           source="chat", created_at=NOW, updated_at=NOW, **fields)


def version(c, note_id: int, snapshot: dict) -> None:
    insert(c, "memory_revision", user_id=1, note_id=note_id, revision=1, at=NOW, actor="chat", action="edit",
           snapshot=json.dumps(snapshot))


def rows(engine, sql: str) -> list[dict]:
    with engine.connect() as c:
        return [dict(row) for row in c.exec_driver_sql(sql).mappings()]


@pytest.fixture
def base(tmp_path):
    """(the engine, its alembic config) of a file at 0039 with one person and a note of every old sort, each with a version."""
    url = "sqlite:///" + (tmp_path / "notebook.db").as_posix()
    new_database(url, "0039")
    engine = create_engine(url)
    with engine.begin() as c:
        insert(c, "user", id=1, provider="workos", subject="s1", claude_can="log", add_back_exercise_kcal=0, created_at=NOW,
               updated_at=NOW, last_seen_at=NOW)
        for note_id, (fields, *_) in OLD.items():
            note(c, note_id, **fields)
            version(c, note_id, {"text": SECRET, "effective_on": "2026-12-20", **dict.fromkeys(FIELDS), **fields})
    yield engine, alembic_config(url)
    engine.dispose()


def test_a_note_of_every_old_sort_comes_up_and_goes_down_and_no_version_is_lost(base):
    engine, config = base
    before = rows(engine, "SELECT * FROM memory_note ORDER BY id")
    versions = rows(engine, "SELECT * FROM memory_revision ORDER BY id")
    for _ in range(2):
        command.upgrade(config, "0040")
        after = {row["id"]: row for row in rows(engine, "SELECT * FROM memory_note")}
        assert {n: (json.loads(row["about"]), row["lasts"], row["kind"]) for n, row in after.items()} == {
            n: (about, lasts, kind) for n, (_, about, lasts, kind) in OLD.items()}
        assert {n: (row["until"], row["for_date"], row["text"]) for n, row in after.items()} == {
            row["id"]: (row["until"], row["for_date"], row["text"]) for row in before}
        assert rows(engine, "SELECT * FROM memory_revision ORDER BY id") == versions
        command.downgrade(config, "0039")
        # A preference has no word of its own since: it comes back the fact it was read as.
        assert rows(engine, "SELECT * FROM memory_note ORDER BY id") == [
            {**row, "kind": "fact" if row["kind"] == "preference" else row["kind"]} for row in before]
        assert rows(engine, "SELECT * FROM memory_revision ORDER BY id") == versions


def test_a_version_kept_since_goes_down_in_the_older_form_and_a_passing_one_with_its_last_day(base):
    engine, config = base
    command.upgrade(config, "0040")
    new = {"text": SECRET, "effective_on": "2026-12-20", "until": None, "for_date": None, "kind": "limit",
           "about": '["family:bench_press"]', "lasts": "passing"}
    with engine.begin() as c:
        c.exec_driver_sql("DELETE FROM memory_revision WHERE note_id = 1")
        version(c, 1, new)
    command.downgrade(config, "0039")
    [held] = rows(engine, "SELECT snapshot FROM memory_revision WHERE note_id = 1")
    assert json.loads(held["snapshot"]) == {
        "text": SECRET, "effective_on": "2026-12-20", "until": "2027-01-02", "for_date": None, "kind": "constraint",
        "exercise": None, "family": "bench_press", "body_region": None, "subject": None}


TOO_NEW = {
    "a word of the person's own": dict(about='["word:dubai"]'),
    "more than one thing of a sort": dict(about='["part:shoulders","part:chest"]'),
    "something with no field before 0040": dict(about='["kit:barbell"]'),
    "of kind trying": dict(about='["figure:food"]', kind="trying"),
    "about nothing in particular, with no end": dict(about='["word:general"]'),
}


@pytest.mark.parametrize("why", TOO_NEW)
def test_the_way_down_refuses_a_note_the_older_form_cannot_hold_with_a_count_and_none_of_its_words(base, why):
    engine, config = base
    command.upgrade(config, "0040")
    with engine.begin() as c:
        note(c, 90, lasts="until changed", **TOO_NEW[why])
    before = rows(engine, "SELECT * FROM memory_note ORDER BY id")
    with pytest.raises(RuntimeError, match=f"1 rows of memory_note .*{why}") as refused:
        command.downgrade(config, "0039")
    assert SECRET not in str(refused.value) and "dubai" not in str(refused.value)
    assert rows(engine, "SELECT * FROM memory_note ORDER BY id") == before


def test_the_way_down_refuses_a_kept_version_too(base):
    engine, config = base
    command.upgrade(config, "0040")
    with engine.begin() as c:
        version(c, 2, {"text": SECRET, "effective_on": "2026-12-20", "until": None, "kind": "fact", "about": '["word:dubai"]',
                       "lasts": "passing"})
    with pytest.raises(RuntimeError, match="1 rows of memory_revision about a word of the person's own"):
        command.downgrade(config, "0039")


def _place(c):
    insert(c, "person_order", user_id=1, place=1, kind="note", ref_id=1)


def _climb(c, **fields):
    insert(c, "activity_climb", **{**dict(
        id=14, user_id=1, date="2026-12-20", zone="UTC", logged_by="web", dedupe_key="k", revision=1, scale="V", grade="V4",
        attempts=None, completed=1, created_at=NOW, updated_at=NOW), **fields})


@pytest.mark.parametrize("write, what", [(_place, "rows of person_order"), (_climb, "rows of activity_climb with no tries")])
def test_the_way_down_refuses_a_place_given_and_a_climb_with_no_tries(base, write, what):
    engine, config = base
    command.upgrade(config, "0040")
    with engine.begin() as c:
        write(c)
    with pytest.raises(RuntimeError, match=f"1 {what}"):
        command.downgrade(config, "0039")


def test_a_climb_and_its_table_come_through_and_the_steps_before_still_go_down(base):
    engine, config = base
    made = "SELECT type, name, replace(sql, '\"activity_climb\"', 'activity_climb') AS sql FROM sqlite_master WHERE tbl_name = 'activity_climb' ORDER BY name"
    with engine.begin() as c:
        _climb(c, attempts=3, details='{"rpe":8}')
    before, climbs = rows(engine, made), rows(engine, "SELECT * FROM activity_climb")
    command.upgrade(config, "0040")
    assert rows(engine, "SELECT * FROM activity_climb") == climbs
    command.downgrade(config, "0039")
    assert rows(engine, made) == before and rows(engine, "SELECT * FROM activity_climb") == climbs
    command.upgrade(config, "0040")
    with engine.begin() as c:
        c.exec_driver_sql("UPDATE activity_climb SET details = NULL")
    command.downgrade(config, "0036")
    assert "details" not in rows(engine, "SELECT * FROM activity_climb")[0]


def test_the_table_takes_the_new_kinds_and_a_last_day_only_with_the_word_for_one(base):
    engine, config = base
    command.upgrade(config, "0040")
    wrong = [dict(kind="constraint", lasts="passing"), dict(lasts="forever"), dict(lasts="until day"),
             dict(lasts="passing", until="2027-01-01")]
    for fields in wrong:
        with pytest.raises(IntegrityError), engine.begin() as c:
            note(c, 91, about='["word:x"]', **fields)
    with engine.begin() as c:
        note(c, 91, about='["word:x"]', kind="trying", lasts="until day", until="2027-01-01")


def test_a_place_goes_with_the_account_and_a_thing_has_one_place(base):
    engine, config = base
    command.upgrade(config, "0040")
    with engine.begin() as c:
        _place(c)
    with pytest.raises(IntegrityError), engine.begin() as c:
        _place(c)
    with engine.begin() as c:
        c.exec_driver_sql("PRAGMA foreign_keys = ON")
        c.exec_driver_sql('DELETE FROM "user" WHERE id = 1')
    assert rows(engine, "SELECT * FROM person_order") == []


def test_the_models_are_what_the_migration_makes(base):
    engine, config = base
    command.upgrade(config, "head")
    with engine.connect() as c:
        context = MigrationContext.configure(c, opts={"compare_type": True, "compare_server_default": True})
        assert compare_metadata(context, Base.metadata) == []


def test_the_frozen_file_names_the_family_of_every_lift_as_the_app_has_it():
    from app import exercises
    assert notebook_v1.FAMILY == {m.key: m.family for m in exercises.MOVEMENTS if m.family}
