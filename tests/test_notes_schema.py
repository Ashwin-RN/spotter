"""Notes on every entry, T1: migration 0035 over written rows, up, down and up again, each refusal of the downgrade, and
the models against the migration. Synthetic data only; SQLite files of the test's own; no network."""

import json

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, create_engine, event, inspect as sa_inspect

import app.main  # noqa: F401 - every model of the app, before the metadata is compared
from app import weight_store
from app.models import Base
from tests.conftest import alembic_config, new_database

NOW = "2026-12-22 08:00:00.000000"
PAST, FUTURE = "2020-01-01 00:00:00.000000", "2099-01-01 00:00:00.000000"
FOUR = ("weight_reading", "measurement_event", "food_log", "activity_climb")
SECRET = "slept badly, knee sore"  # no refusal may hold any of it
NOTE = {"id": 5, "revision": 1, "kind": "fact", "subject": "body", "text": SECRET}
NOTE_CHECKS = {"ck_memory_note_identity", "ck_memory_note_text", "ck_memory_note_kind", "ck_memory_note_subject",
               "ck_memory_note_state", "ck_memory_note_source"}
NOTE_INDEXES = {"ix_memory_note_subject", "ix_memory_note_exercise", "ix_memory_note_family"}


def _insert(c, table: str, **values) -> None:
    names = ", ".join(f'"{name}"' for name in values)
    c.exec_driver_sql(f'INSERT INTO "{table}" ({names}) VALUES ({", ".join("?" * len(values))})',
                      tuple(values.values()))


def _seed(c) -> None:
    """At 0034: one person with a row of each of the 5 tables, a note's 2 versions, and one kept version of each entry
    with no note, which never holds the key. A lift session's version always holds it."""
    _insert(c, "user", id=1, provider="workos", subject="s1", claude_can="log", add_back_exercise_kcal=0,
            created_at=NOW, updated_at=NOW, last_seen_at=NOW)
    timed = dict(user_id=1, date="2026-12-20", zone="UTC", logged_by="web", dedupe_key="k", revision=2, created_at=NOW,
                 updated_at=NOW)
    _insert(c, "weight_reading", id=11, kg=80, original_value="80", original_unit="kg", **timed)
    _insert(c, "measurement_event", id=12, kind="waist", mode="total", value=80, unit="cm", original_value="80",
            original_unit="cm", **timed)
    _insert(c, "food_log", id=13, meal="lunch", description="Rice", kcal=200, source="you_said", estimated=0, **timed)
    _insert(c, "activity_climb", id=14, scale="V", grade="V4", attempts=3, completed=1, **timed)
    _insert(c, "memory_note", id=5, user_id=1, revision=1, kind="fact", subject="body", text=SECRET,
            effective_on="2026-12-20", state="active", source="chat", created_at=NOW, updated_at=NOW)
    for revision in (1, 2):
        _insert(c, "memory_revision", user_id=1, note_id=5, revision=revision, at=NOW, actor="chat", action="edit",
                snapshot=json.dumps({**NOTE, "revision": revision}))
    _version(c, "weight_reading", {"date": "2026-12-19", "kg": 81})
    _version(c, "measurement_event", {"date": "2026-12-19", "value": 81})
    _version(c, "food_log", {"date": "2026-12-19", "kcal": 210})
    _version(c, "activity_climb", {"date": "2026-12-19", "grade": "V3"})
    _insert(c, "fitness_revision", user_id=1, kind="lift_session", entry_id=1, created_at=NOW, by="web", why="edit",
            before=json.dumps({"notes": SECRET}))
    _insert(c, "import_batch", id=1, user_id=1, source_digest="d", status="published", ready=1, duplicate=0, changed=0,
            ambiguous=0, excluded=0, invalid=0, created_at=NOW, published_at=NOW, expires_at=FUTURE)


IDS = {"weight_reading": 11, "measurement_event": 12, "food_log": 13, "activity_climb": 14}
HISTORY = {"weight_reading": "weight_revision", "measurement_event": "measurement_revision"}
KINDS = {"food_log": "food_entry", "activity_climb": "climb"}


def _version(c, table: str, snapshot: dict, revision: int = 1) -> None:
    """A kept version of the seeded row of one of the four tables, in its own history."""
    if table in HISTORY:
        _insert(c, HISTORY[table], user_id=1, entry_id=IDS[table], revision=revision, at=NOW, actor="web",
                action="edit", snapshot=json.dumps(snapshot))
    else:
        _insert(c, "fitness_revision", user_id=1, kind=KINDS[table], entry_id=IDS[table], created_at=NOW, by="web",
                why="edit", before=json.dumps(snapshot))


def _run(c, state: str) -> None:
    accepted = state not in ("checking", "ready")
    _insert(c, "import_run", user_id=1, batch_id=1, state=state, reason="stuck" if state == "paused" else None,
            by="web", created_at=NOW, updated_at=NOW, accepted_at=NOW if accepted else None, plan_version=1,
            accepted_version=1 if accepted else None)


def _dump(engine) -> dict:
    """The whole database: its schema as written, and every row of every table."""
    with engine.connect() as c:
        schema = c.exec_driver_sql("SELECT type, name, sql FROM sqlite_master ORDER BY type, name").all()
        return {"schema": schema, **{name: sorted(map(repr, c.exec_driver_sql(f'SELECT * FROM "{name}"').all()))
                                     for kind, name, _ in schema if kind == "table"}}


def _history(engine) -> list:
    with engine.connect() as c:
        return c.exec_driver_sql("SELECT * FROM memory_revision ORDER BY id").all()


@pytest.fixture
def at_0034(tmp_path):
    """(the alembic config, an engine) on a database at 0034 with the seeded rows."""
    url = "sqlite:///" + (tmp_path / "notes.db").as_posix()
    engine, cfg = create_engine(url), alembic_config(url)
    new_database(url, "0034")
    with engine.begin() as c:
        _seed(c)
    try:
        yield cfg, engine
    finally:
        engine.dispose()


@pytest.fixture
def at_0035(at_0034):
    command.upgrade(at_0034[0], "0035")
    return at_0034


def test_0035_up_down_and_up_again_over_written_rows(at_0034):
    cfg, engine = at_0034
    history, before = _history(engine), _dump(engine)
    assert len(history) == 2

    def nullable(c):
        return {x["name"]: x["nullable"] for x in sa_inspect(c).get_columns("memory_note")}

    def rules(c):
        found = sa_inspect(c)
        assert {x["name"] for x in found.get_check_constraints("memory_note")} == NOTE_CHECKS
        assert {x["name"] for x in found.get_indexes("memory_note")} == NOTE_INDEXES
        assert [k["options"].get("ondelete") for k in found.get_foreign_keys("memory_revision")
                if k["referred_table"] == "memory_note"] == ["CASCADE"]

    for _ in range(2):
        command.upgrade(cfg, "0035")
        assert _history(engine) == history  # each version's contents, not only their count
        with engine.connect() as c:
            for table in FOUR:
                assert c.exec_driver_sql(f"SELECT id, notes FROM {table}").all() == [(IDS[table], "")]
            assert nullable(c)["kind"] and nullable(c)["subject"] and not nullable(c)["text"]
            rules(c)
            assert c.exec_driver_sql("SELECT id, kind, subject, text FROM memory_note").all() == [
                (5, "fact", "body", SECRET)]
        command.downgrade(cfg, "0034")
        assert _history(engine) == history
        with engine.connect() as c:
            for table in FOUR:
                assert "notes" not in {x["name"] for x in sa_inspect(c).get_columns(table)}
            assert not nullable(c)["kind"] and not nullable(c)["subject"]
            rules(c)
    after = _dump(engine)
    assert {t: rows for t, rows in after.items() if t != "schema"} == {
        t: rows for t, rows in before.items() if t != "schema"}


def test_at_0035_a_note_takes_no_kind_and_a_raw_insert_that_names_no_notes_works(at_0035):
    _, engine = at_0035
    with engine.begin() as c:
        c.exec_driver_sql("UPDATE memory_note SET kind = NULL, subject = NULL")
        _insert(c, "weight_reading", id=21, user_id=1, date="2026-12-21", zone="UTC", kg=80, original_value="80",
                original_unit="kg", logged_by="web", dedupe_key="k", revision=1, created_at=NOW, updated_at=NOW)
        assert c.exec_driver_sql("SELECT notes FROM weight_reading WHERE id = 21").scalar() == ""


# ---------------------------------------------------------------- the downgrade refuses, and changes nothing

def _set_note(table):
    def change(c):
        c.exec_driver_sql(f"UPDATE {table} SET notes = ?", (SECRET,))
    return change


def _kept_note(table):
    """The entry's note cleared, while its kept version still holds the text."""
    def change(c):
        _version(c, table, {"date": "2026-12-19", "notes": SECRET}, revision=3)
    return change


def _null_note(column):
    def change(c):
        c.exec_driver_sql(f"UPDATE memory_note SET {column} = NULL")
    return change


def _null_version(column):
    def change(c):
        _insert(c, "memory_revision", user_id=1, note_id=5, revision=3, at=NOW, actor="chat", action="edit",
                snapshot=json.dumps({**NOTE, column: None}))
    return change


def _proposal(c, expires_at=FUTURE):
    _insert(c, "weight_proposal", user_id=1, token="t", channel="claude", authority="a", evidence="e",
            payload=json.dumps({"kg": 95, "notes": SECRET}), expires_at=expires_at)


def _staged(c, expires_at=FUTURE):
    _insert(c, "import_batch", id=2, user_id=1, source_digest="d", status="staged", ready=1, duplicate=0, changed=0,
            ambiguous=0, excluded=0, invalid=0, created_at=NOW, expires_at=expires_at)


def _review(c):
    _run(c, "done")
    _insert(c, "import_part", user_id=1, batch_id=1, number=1, state="review", reason="changed", entries=1, sets=0,
            from_date="2024-03-01", to_date="2024-03-01", payload="{}")


REFUSED = {**{f"a note on {t}": _set_note(t) for t in FOUR},
           **{f"a kept note on {t}": _kept_note(t) for t in FOUR},
           "a note with no kind": _null_note("kind"), "a note with no subject": _null_note("subject"),
           "a version with no kind": _null_version("kind"), "a version with no subject": _null_version("subject"),
           "a held weigh-in": _proposal, "a staged import": _staged,
           **{f"a run {state}": (lambda c, state=state: _run(c, state))
              for state in ("checking", "ready", "queued", "writing", "waiting", "paused", "undoing")},
           "a part in review": _review}


@pytest.mark.parametrize("change", REFUSED.values(), ids=REFUSED)
def test_down_refuses_and_changes_nothing(at_0035, change):
    cfg, engine = at_0035
    with engine.begin() as c:
        change(c)
    before = _dump(engine)
    with pytest.raises(RuntimeError) as refused:
        command.downgrade(cfg, "0034")
    said = str(refused.value)
    assert "1 " in said and not any(word in said for word in ("slept", "knee", "sore")), said
    assert _dump(engine) == before


def test_down_counts_past_one_batch_of_versions_and_says_every_reason_at_once(at_0035):
    cfg, engine = at_0035
    with engine.begin() as c:
        for n in range(2_500):
            _version(c, "weight_reading", {"kg": 80, **({"notes": SECRET} if n >= 1_200 else {})}, revision=n + 10)
        _set_note("food_log")(c)
        _proposal(c)
    with pytest.raises(RuntimeError) as refused:
        command.downgrade(cfg, "0034")
    said = str(refused.value)
    assert "1300 " in said and said.count("1 ") >= 2 and "slept" not in said


def test_down_reads_in_batches_and_changes_the_schema_out_of_them(at_0035):
    """The batches are the version queries' own. Set on the connection, they stay on it, and PostgreSQL then runs the
    next ALTER TABLE as a cursor, which it refuses (found on PostgreSQL 17, 2026-12-22)."""
    cfg, _ = at_0035
    ran = []

    @event.listens_for(Engine, "before_cursor_execute")
    def seen(conn, cursor, statement, parameters, context, executemany):
        ran.append((statement, bool(context and context.execution_options.get("yield_per"))))
    try:
        command.downgrade(cfg, "0034")
    finally:
        event.remove(Engine, "before_cursor_execute", seen)
    batched = [statement for statement, batches in ran if batches]
    assert len(batched) == 4 and all(s.startswith("SELECT") and "_revision" in s for s in batched), batched
    assert any(s.lstrip().startswith(("ALTER", "CREATE", "DROP")) for s, _ in ran)


def test_down_passes_with_an_ended_proposal_an_ended_preview_and_a_finished_run(at_0035):
    cfg, engine = at_0035
    with engine.begin() as c:
        _proposal(c, PAST)
        _staged(c, PAST)
        _run(c, "done")
        # A receipt's kept answer is replayed as text: it does not count.
        _insert(c, "fitness_receipt", user_id=1, key="k", operation="log", answer=json.dumps({"notes": SECRET}),
                expires_at=FUTURE)
    command.downgrade(cfg, "0034")
    with engine.connect() as c:
        assert c.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0034"


def test_down_refuses_as_offline_sql():
    cfg = alembic_config("postgresql+psycopg://spotter@db.invalid/spotter")  # offline: never connects
    with pytest.raises(RuntimeError):
        command.downgrade(cfg, "0035:0034", sql=True)


def test_the_models_and_0035_agree(tmp_path):
    url = "sqlite:///" + (tmp_path / "models.db").as_posix()
    engine = create_engine(url)
    command.upgrade(alembic_config(url), "head")
    try:
        with engine.connect() as c:
            assert compare_metadata(MigrationContext.configure(c, opts={"compare_server_default": True}),
                                    Base.metadata) == []
    finally:
        engine.dispose()
    for table in FOUR:
        column = Base.metadata.tables[table].c.notes
        assert not column.nullable and str(column.server_default.arg) == "''" and [
            other for other in Base.metadata.tables[table].c if other.name != "details"][-1] is column  # details: 0037
    note = Base.metadata.tables["memory_note"].c
    assert note.kind.nullable and not note.text.nullable
    # 0040: what a note is about and how long it holds are always there, in place of the four columns that could be null
    assert not note.about.nullable and not note.lasts.nullable
    assert not {"exercise", "family", "body_region", "subject"} & set(note.keys())
    assert weight_store.REVISION == "0043"
