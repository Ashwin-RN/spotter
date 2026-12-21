"""P6, step 0 (an import written in parts): migration 0034 up, down and refused while an import is unfinished, the
models against the migration, and the interface the three packages build on (section 5 of the contract): every name,
signature and shape there exactly. Synthetic data only; SQLite files of the test's own; no network."""

import dataclasses
import inspect
import typing
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect as sa_inspect, text
from sqlalchemy.exc import IntegrityError

from app import agent_text, config, import_store, mcp_schemas, weight_store
from app.models import Base
from app.services import account, fields, import_file, import_parts, imports
from tests.conftest import alembic_config

NEW_TABLES = ("import_run", "import_rows", "import_part", "import_run_exercise")
# Section 3's 17 names, as section 12 item 2 lists them.
CHECKS_IN_0034 = {"ck_import_run_state", "ck_import_run_reason", "ck_import_run_paused", "ck_import_run_by",
                  "ck_import_run_version", "ck_import_run_accepted", "ck_import_run_counts", "ck_import_rows_numbers",
                  "ck_import_part_number", "ck_import_part_state", "ck_import_part_reason", "ck_import_part_review",
                  "ck_import_part_sizes", "ck_import_part_dates", "ck_import_item_place", "ck_import_item_grp",
                  "ck_import_item_undo"}
ITEM_CHECKS_BEFORE = {"ck_import_item_entry", "ck_import_item_kind", "ck_import_item_numbers", "ck_import_item_outcome",
                      "ck_import_item_prior", "ck_import_item_source"}
NOW = "2026-12-21 08:00:00.000000"
UNFINISHED_OR_OPEN = ("checking", "ready", "queued", "writing", "waiting", "paused", "undoing")


# ---------------------------------------------------------------- the migration

def _engine(tmp_path, name: str):
    url = "sqlite:///" + (tmp_path / name).as_posix()
    return url, create_engine(url)


def _seed_at_0033(c) -> None:
    """One person, one published batch and one item it wrote, as 0033 holds them."""
    c.exec_driver_sql("INSERT INTO user (id, provider, subject, claude_can, add_back_exercise_kcal, created_at, "
                      "updated_at, last_seen_at) VALUES (1, 'workos', 's1', 'log', 0, ?, ?, ?)", (NOW, NOW, NOW))
    c.exec_driver_sql("INSERT INTO import_batch (id, user_id, source_digest, status, ready, duplicate, changed, "
                      "ambiguous, excluded, invalid, created_at, published_at, expires_at) "
                      "VALUES (1, 1, 'd', 'published', 1, 0, 0, 0, 0, 0, ?, ?, ?)", (NOW, NOW, NOW))
    c.exec_driver_sql("INSERT INTO import_item (id, user_id, batch_id, namespace, source_id, part, occurrence, "
                      "content, outcome, kind, entry_id, revision) "
                      "VALUES (1, 1, 1, 'hevy', 'a1', 0, 1, 'c', 'written', 'bodyweight', 5, 1)")


def _run(c, state: str, reason: str | None = None, accepted: bool | None = None) -> None:
    accepted = state not in ("checking", "ready") if accepted is None else accepted
    c.exec_driver_sql('INSERT INTO import_run (user_id, batch_id, state, reason, "by", created_at, updated_at, '
                      "accepted_at, plan_version, accepted_version) VALUES (1, 1, ?, ?, 'web', ?, ?, ?, 1, ?)",
                      (state, reason, NOW, NOW, NOW if accepted else None, 1 if accepted else None))


def _part(c, number: int, state: str, reason: str | None = None) -> None:
    c.exec_driver_sql("INSERT INTO import_part (user_id, batch_id, number, state, reason, entries, sets, from_date, "
                      "to_date, payload) VALUES (1, 1, ?, ?, ?, 1, 0, '2024-03-01', '2024-03-01', '{}')",
                      (number, state, reason))


def _checks(c) -> dict[str, set[str]]:
    found = sa_inspect(c)
    return {t: {x["name"] for x in found.get_check_constraints(t)} for t in (*NEW_TABLES, "import_item")}


def _head(c) -> str:
    return c.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()


def test_0034_up_down_and_refused_while_unfinished(tmp_path):
    url, engine = _engine(tmp_path, "parts.db")
    cfg = alembic_config(url)
    try:
        command.upgrade(cfg, "0033")
        with engine.begin() as c:
            _seed_at_0033(c)
        command.upgrade(cfg, "0034")
        with engine.connect() as c:
            found = sa_inspect(c)
            assert set(NEW_TABLES) <= set(found.get_table_names())
            checks = _checks(c)
            assert {n for names in checks.values() for n in names} - ITEM_CHECKS_BEFORE == CHECKS_IN_0034
            assert checks["import_run_exercise"] == set()  # it holds no rule
            assert checks["import_item"] >= ITEM_CHECKS_BEFORE  # the rebuild kept every earlier rule
            assert "page" in {col["name"] for col in found.get_columns("import_batch")}
            assert {"position", "ordinal", "grp", "undo", "undo_why"} <= {
                col["name"] for col in found.get_columns("import_item")}
            # the rebuild kept the item and the partial source index; the batch kept AUTOINCREMENT (no rebuild)
            assert c.exec_driver_sql("SELECT id, source_id, position, ordinal, grp, undo FROM import_item").all() == [
                (1, "a1", None, None, None, None)]
            index_sql = dict(c.exec_driver_sql("SELECT name, sql FROM sqlite_master WHERE type = 'index' AND "
                                               "tbl_name = 'import_item'").all())
            assert index_sql["ix_import_item_source"].endswith("WHERE source_id IS NOT NULL")
            assert index_sql["uq_import_item_place"].endswith("WHERE position IS NOT NULL")
            assert index_sql["uq_import_item_updated"].endswith("WHERE outcome = 'updated'")
            assert index_sql["ix_import_item_group"].endswith("WHERE grp IS NOT NULL")
            batch_sql = c.exec_driver_sql("SELECT sql FROM sqlite_master WHERE name = 'import_batch'").scalar()
            assert "AUTOINCREMENT" in batch_sql
            keys = {k["referred_table"]: k for k in found.get_foreign_keys("import_run_exercise")}
            assert keys["exercise"]["options"].get("ondelete") is None  # NO ACTION: a reserved exercise stays

        # Refused while a run is checking, ready or unfinished, and nothing changes
        for state in UNFINISHED_OR_OPEN:
            with engine.begin() as c:
                _run(c, state, "stuck" if state == "paused" else None)
            with pytest.raises(RuntimeError):
                command.downgrade(cfg, "0033")
            with engine.begin() as c:
                assert _head(c) == "0034"
                c.exec_driver_sql("DELETE FROM import_run")
        # Refused while a part is left for the person, even when the run is done
        with engine.begin() as c:
            _run(c, "done")
            _part(c, 1, "done")
            _part(c, 2, "review", "changed")
        with pytest.raises(RuntimeError):
            command.downgrade(cfg, "0033")
        with engine.begin() as c:
            assert _head(c) == "0034"
            c.exec_driver_sql("UPDATE import_part SET state = 'kept' WHERE number = 2")
            c.exec_driver_sql("UPDATE import_item SET position = 3, ordinal = 0, grp = 1, undo = 'kept'")

        # A done run with no part in review: down, every addition gone, the record as 0033 had it
        command.downgrade(cfg, "0033")
        with engine.connect() as c:
            found = sa_inspect(c)
            assert _head(c) == "0033"
            assert not set(NEW_TABLES) & set(found.get_table_names())
            assert "page" not in {col["name"] for col in found.get_columns("import_batch")}
            assert not {"position", "ordinal", "grp", "undo", "undo_why"} & {
                col["name"] for col in found.get_columns("import_item")}
            assert {x["name"] for x in found.get_check_constraints("import_item")} == ITEM_CHECKS_BEFORE
            assert {i["name"] for i in found.get_indexes("import_item")} == {
                "ix_import_item_batch", "ix_import_item_entry", "ix_import_item_source"}
            assert c.exec_driver_sql("SELECT id, source_id FROM import_item").all() == [(1, "a1")]
            assert "AUTOINCREMENT" in c.exec_driver_sql(
                "SELECT sql FROM sqlite_master WHERE name = 'import_batch'").scalar()
        command.upgrade(cfg, "0034")
        with engine.connect() as c:
            assert _head(c) == "0034"
    finally:
        engine.dispose()


def test_0034_downgrade_refuses_as_offline_sql(tmp_path):
    cfg = alembic_config("postgresql+psycopg://spotter@db.invalid/spotter")  # offline: never connects
    with pytest.raises(RuntimeError):
        command.downgrade(cfg, "0034:0033", sql=True)


def test_the_rules_of_0034_refuse_what_section_3_refuses(tmp_path):
    url, engine = _engine(tmp_path, "rules.db")
    command.upgrade(alembic_config(url), "0034")
    try:
        with engine.begin() as c:
            _seed_at_0033(c)
        bad_runs = [("paused", None, True),  # paused needs a reason
                    ("writing", "stuck", True),  # a reason only while paused
                    ("checking", None, True),  # checking has no accepted_at
                    ("writing", None, False),  # writing has one
                    ("lost", None, True)]
        for state, reason, accepted in bad_runs:
            with pytest.raises(IntegrityError), engine.begin() as c:
                _run(c, state, reason, accepted)
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.exec_driver_sql('INSERT INTO import_run (user_id, batch_id, state, "by", created_at, updated_at, '
                              "plan_version, accepted_version, accepted_at) VALUES (1, 1, 'writing', 'web', ?, ?, 2, "
                              "1, ?)", (NOW, NOW, NOW))  # the plan cannot change after the yes
        with engine.begin() as c:
            _run(c, "writing")
            assert c.exec_driver_sql("SELECT generation, attempts, plan_version, rows_total FROM import_run").one() \
                == (0, 0, 1, 0)
        bad_parts = [(0, "todo", None), (1, "review", None), (1, "todo", "changed"), (1, "kept", None),
                     (1, "lost", None), (1, "review", "other")]
        for number, state, reason in bad_parts:
            with pytest.raises(IntegrityError), engine.begin() as c:
                _part(c, number, state, reason)
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.exec_driver_sql("INSERT INTO import_part (user_id, batch_id, number, state, entries, sets, from_date, "
                              "to_date, payload) VALUES (1, 1, 1, 'todo', 1, 0, '2024-03-02', '2024-03-01', '{}')")
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.exec_driver_sql("INSERT INTO import_rows (user_id, batch_id, chunk, \"rows\", payload) "
                              "VALUES (1, 1, 0, 1, 'x')")
        for change in ("position = 1", "ordinal = 0", "position = 0, ordinal = 0", "position = 1, ordinal = -1",
                       "grp = 0", "undo = 'lost'"):
            with pytest.raises(IntegrityError), engine.begin() as c:
                c.exec_driver_sql(f"UPDATE import_item SET {change}")
        with engine.begin() as c:
            c.exec_driver_sql("UPDATE import_item SET position = 1, ordinal = 0, grp = 1, undo = 'reverted'")
    finally:
        engine.dispose()


def test_the_models_and_0034_agree(tmp_path):
    url, engine = _engine(tmp_path, "models.db")
    command.upgrade(alembic_config(url), "head")
    try:
        with engine.connect() as c:
            assert compare_metadata(MigrationContext.configure(c, opts={"compare_server_default": True}),
                                    Base.metadata) == []
            built = _checks(c)
        modelled = {t: {x.name for x in Base.metadata.tables[t].constraints if x.__class__.__name__ ==
                        "CheckConstraint"} for t in built}
        assert built == modelled
        found = sa_inspect(engine)
        for table in NEW_TABLES:
            assert {col["name"] for col in found.get_columns(table)} == set(Base.metadata.tables[table].c.keys())
            assert "user_id" in Base.metadata.tables[table].c  # each table of 0034 holds a user_id
    finally:
        engine.dispose()
    assert weight_store.REVISIONS[-1] == "0034" and weight_store.heads_for() == ("0034",)
    for name, model in (("import_run", import_store.Run), ("import_rows", import_store.Rows),
                        ("import_part", import_store.Part), ("import_run_exercise", import_store.RunExercise)):
        assert model.__table__.name == name
        assert fields.OTHER_TABLES[name].startswith("Internal: ")
    assert {"page"} <= set(import_store.Batch.__table__.c.keys())
    assert {"position", "ordinal", "grp", "undo", "undo_why"} <= set(import_store.Item.__table__.c.keys())


def test_erasure_names_the_four_tables_in_order():
    order = [model.__table__.name for model in account.IMPORTS]
    assert order == ["import_item", "import_stage", "import_rows", "import_choice", "import_undo", "import_part",
                     "import_run_exercise", "import_run", "import_batch", "import_mapping", "import_shape_seen"]
    erased = [model.__table__.name for model in account.ERASED]
    assert erased.index("import_run_exercise") < erased.index("exercise")


# ---------------------------------------------------------------- the interface (section 5)

def test_the_constants_are_section_5_s():
    p = import_parts
    assert (p.SMALL_ENTRIES, p.SMALL_SETS, p.SMALL_ROWS) == (2_000, 10_000, 2_000)
    assert (p.PART_ENTRIES, p.PART_SETS, p.DAY_MOST, p.DAY_SETS) == (1_000, 7_000, 5_000, 7_000)
    assert p.ROWS_BYTES == 8_388_608 and p.UNDO_PART == 2_000 and p.REVIEW_DAYS == 30
    assert p.LEASE == timedelta(seconds=120) and p.CHECK_LEASE == timedelta(seconds=900)
    assert p.BACKOFF_MINUTES == (1, 5, 15, 60) and p.ACCOUNT_RECHECK == timedelta(minutes=15)
    assert p.POLL_SECONDS == 30 and p.JOIN_SECONDS == 30
    assert p.UNFINISHED == ("queued", "writing", "waiting", "paused", "undoing")
    assert p.DAY_MOST < imports.FOLDED_IMPORT_LIMIT


SHAPES = {
    "Decision": {"out": dict, "bound": dict},
    "Part": {"number": int, "entries": int, "sets": int, "cost": int, "from_date": date, "to_date": date,
             "payload": dict},
    "Window": {"now": int, "later": int, "next_at": datetime | None},
    "Plan": {"version": int, "parts": tuple[import_parts.Part, ...], "exercises": tuple[tuple[int, int | None], ...],
             "entries": int, "sets": int, "rows": int, "today": date, "zone": str, "preview": dict,
             "first": date | None, "last": date | None, "window": import_parts.Window},
    "Receipt": {"batch": int, "state": str, "accepted": bool, "entries": int, "written": int, "waiting": int,
                "next_at": datetime | None, "error": str | None},
    "Progress": {"state": str, "reason": str | None, "entries_total": int, "entries_written": int,
                 "parts_total": int, "parts_done": int, "review": int, "next_at": datetime | None,
                 "undo_total": int, "undo_done": int, "first": date | None, "last": date | None},
    "Span": {"first": date, "last": date, "batches": tuple[int, ...]},
}


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_each_shape_is_frozen_with_its_fields_and_types_in_order(name):
    shape = getattr(import_parts, name)
    assert dataclasses.is_dataclass(shape) and shape.__dataclass_params__.frozen
    assert [f.name for f in dataclasses.fields(shape)] == list(SHAPES[name])
    assert typing.get_type_hints(shape) == SHAPES[name]
    defaults = {f.name: f.default for f in dataclasses.fields(shape) if f.default is not dataclasses.MISSING}
    assert defaults == ({"error": None} if name == "Receipt" else {})


SIGNATURES = {
    "small": "(rows: list) -> bool",
    "unfinished": "(s, user_id: int) -> bool",
    "put_rows": "(s, user_id: int, batch_id: int, rows: list) -> None",
    "stage_rows": "(s, user_id: int, batch_id: int) -> list",
    "prepare": "(s, user, batch, rows, meta, choices, *, decision=None) -> app.services.import_parts.Plan",
    "bind": "(s, user, batch, plan, by, *, token=True) -> dict",
    "accept": "(s, user, batch, version: int, by: str) -> app.services.import_parts.Receipt",
    "stop": "(s, user, batch, code: str, by: str) -> app.services.import_parts.Receipt",
    "keep_yours": "(s, user, batch, number: int) -> app.services.import_parts.Receipt",
    "progress": "(s, user_id: int, batch_id: int) -> app.services.import_parts.Progress | None",
    "writing_span": "(s, user_id: int) -> app.services.import_parts.Span | None",
    "reserved": "(s, user_id: int) -> set[int]",
    "unwritten": "(s, user_id: int) -> collections.abc.Iterator[list]",
    "run_once": "(now=None) -> bool",
    "run_until_idle": "(limit: int = 1000, now=None) -> int",
    "wake": "(s=None) -> None",
    "start": "(admission) -> app.services.import_parts.Runner",
}


@pytest.mark.parametrize("name", sorted(SIGNATURES))
def test_each_function_has_section_5_s_signature_and_a_docstring(name):
    function = getattr(import_parts, name)
    assert str(inspect.signature(function)) == SIGNATURES[name]
    assert (function.__doc__ or "").strip()


def test_the_runner_closes_and_the_other_modules_carry_their_step_0_names():
    assert str(inspect.signature(import_parts.Runner.close)) == "(self) -> None"
    assert typing.get_type_hints(import_parts.unwritten)["return"] == Iterator[list]
    assert str(inspect.signature(imports.decide)) == "(s, user, rows: list, units: dict, bound: dict) -> " \
                                                      "'import_parts.Decision'"
    assert str(inspect.signature(imports.write_units)) == "(s, user, part_units: list, zone: str) -> list[dict]"
    assert str(inspect.signature(import_file.published)) == \
        "(s, user_id: int, batch, rows: list, *, hides: bool = True) -> None"
    assert str(inspect.signature(import_file._meta)) == "(s, batch) -> dict"
    for name in ("IMPORT_ACCEPTED", "IMPORT_PROGRESS", "IMPORT_SPAN_NOTE"):
        assert isinstance(getattr(agent_text, name), str) and getattr(agent_text, name)
    assert config.Settings(authkit_domain=None, mcp_resource_url=None).import_runner is False
    assert config.load_settings({}).import_runner is True
    assert config.load_settings({"IMPORT_RUNNER": "0"}).import_runner is False
    _, result = mcp_schemas.folded_import(agent_text)
    accepted = result.model_fields["accepted"]
    assert accepted.annotation == (bool | None) and accepted.default is None and not accepted.is_required()
    assert accepted.description == agent_text.IMPORT_RESULT_WORDS["accepted"]


def test_meta_reads_the_batch_then_the_token_then_nothing():
    batch = SimpleNamespace(page='{"units": {"weight_unit": "kg"}, "source": "hevy"}', proposal=None, user_id=1)
    assert import_file._meta(None, batch) == {"units": {"weight_unit": "kg"}, "source": "hevy"}
    assert import_file._meta(None, SimpleNamespace(page=None, proposal=None, user_id=1)) == {}


def test_published_keeps_the_hidden_marks_only_when_told(db_session, make_user, monkeypatch):
    person = make_user().id
    calls = []
    monkeypatch.setattr(import_file, "_published_hides", lambda s, user_id, batch: calls.append(batch.id))
    batch = SimpleNamespace(id=10**6, made=None)
    import_file.published(db_session, person, batch, [], hides=False)
    assert calls == []
    import_file.published(db_session, person, batch, [])
    assert calls == [10**6]
