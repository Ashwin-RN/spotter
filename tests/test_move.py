"""Stage 11, B1: the one command that moves a database to the new stores (app/move.py), on SQLite.

Every test starts from a copy of one database made by the migrations, bare or holding an entry of each old kind, with
the clock frozen. "Whole" means the database's own dump: every table, row, index and trigger. PostgreSQL's half
(sessions, rights, sequences, a killed process) is the rig's; here only the statements it would send are read.
Synthetic data; no network."""

import shutil
import sqlite3
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic import command
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import OperationalError

from app import config, db, exercises, fitness_store, measure_store, move, services, weight_store
from app.config import ROOT, load_settings
from app.models import Base
from app.services import consent, context_activity
from tests.conftest import alembic_config, claims, new_database, settings, sign
from tests.test_rebirth_activity_surfaces import call

NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
WRITER = "stores-1"
NAMES = [area.name for area in fitness_store.areas()]
# Each old table's row, by its kind. {id} is the row's id; user 1 owns them all.
STAMP = "'2026-12-12 08:00:00','2026-12-12 08:00:00'"
ROWS = {
    "bodyweight": f"""INSERT INTO bodyweight(id,user_id,date,kg,logged_by,dedupe_key,created_at,updated_at)
        VALUES ({{id}},1,'2026-12-12',75,'web','old',{STAMP})""",
    "measurement": f"""INSERT INTO measurement(id,user_id,date,kind,value,unit,logged_by,dedupe_key,created_at,
        updated_at) VALUES ({{id}},1,'2026-12-12','waist',84,'cm','web','old',{STAMP})""",
    "lift_session": f"""INSERT INTO lift_session(id,user_id,date,notes,dedupe_key,logged_by,created_at,updated_at)
        VALUES ({{id}},1,'2026-12-12','','old','web',{STAMP})""",
    "cardio_entry": f"""INSERT INTO cardio_entry(id,user_id,date,exercise_id,minutes,notes,dedupe_key,logged_by,
        created_at,updated_at) VALUES ({{id}},1,'2026-12-12',(SELECT id FROM exercise WHERE name = 'Outdoor Run'),41,'',
        'old','web',{STAMP})""",
    "climb": """INSERT INTO context_climb(id,user_id,on_date,scale,grade,attempts,completed,request_key)
        VALUES ({id},1,'2026-12-12','V','V3',2,1,'old-{id}')""",
    "saved_food": f"""INSERT INTO saved_food(id,user_id,name,name_key,serving_label,kcal_per_serving,created_at,
        updated_at) VALUES ({{id}},1,'Roti {{id}}','roti {{id}}','1 roti',99,{STAMP})""",
    "food_entry": f"""INSERT INTO food_entry(id,user_id,date,meal,description,kcal,source,estimated,dedupe_key,
        logged_by,created_at,updated_at) VALUES ({{id}},1,'2026-12-12','lunch','Dal',180,'you_said',0,'old','web',
        {STAMP})""",
    "goal": f"""INSERT INTO goal(id,user_id,kind,unit,start_value,start_date,direction,target_value,status,text,
        created_at,updated_at) VALUES ({{id}},1,'bodyweight','kg',80,'2026-12-12','down',75,'open','',{STAMP})""",
    "routine": f"""INSERT INTO routine(id,user_id,name,name_key,lifts,saved_on,created_at,updated_at)
        VALUES ({{id}},1,'Legs','legs','[]','2026-12-12',{STAMP})""",
    "program": f"""INSERT INTO program(id,user_id,name,start_on,blocks,created_at,updated_at)
        VALUES ({{id}},1,'Winter','2026-12-12','[]',{STAMP})""",
}


# ---------------------------------------------------------------- the databases
pytestmark = pytest.mark.old_side  # it starts before the move, and goes with app/move.py


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """One bare database at the last migration, with the exercise list, and one with an entry of each kind in ROWS."""
    folder = tmp_path_factory.mktemp("move")
    bare, filled = folder / "bare.db", folder / "filled.db"
    new_database(address(bare))
    engine = db.make_engine(address(bare))
    with db.sessionmaker(engine)() as s:
        exercises.sync(s)
        s.commit()
    engine.dispose()
    shutil.copyfile(bare, filled)
    c = sqlite3.connect(filled)
    c.execute(f"""INSERT INTO user (id,provider,subject,time_zone,created_at,updated_at,last_seen_at)
        VALUES (1,'workos','before','UTC',{STAMP},'2026-12-12 08:00:00')""")
    for n, row in enumerate(ROWS.values(), start=1):
        c.execute(row.format(id=10 * n))
    for key, at in (("fresh", "2026-12-17 01:00:00"), ("ended", "2026-12-10 01:00:00")):
        c.execute("INSERT INTO write_key(user_id,key,function,fingerprint,answer,created_at) VALUES (1,?,'log','f',"
                  "'{\"id\": 10}',?)", (key, at))
    c.commit()
    c.close()
    return bare, filled


def address(path) -> str:
    return f"sqlite:///{Path(path).as_posix()}"


def dump(path) -> list[str]:
    c = sqlite3.connect(path)
    try:
        return list(c.iterdump())
    finally:
        c.close()


def run(path, *statements) -> None:
    c = sqlite3.connect(path)
    for statement in statements:
        c.execute(statement)
    c.commit()
    c.close()


class Copy:
    """One test's own copy, its file and an engine on it."""

    def __init__(self, source, folder):
        self.path = folder / "this.db"
        shutil.copyfile(source, self.path)
        self.engine = db.make_engine(address(self.path))

    def check(self, **kwargs):
        return move.check(self.engine, **kwargs)

    def move(self, writer=WRITER, **kwargs):
        return move.move(self.engine, writer=writer, **kwargs)

    def dump(self):
        return dump(self.path)


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: NOW)


@pytest.fixture
def bare(made, tmp_path):
    base = Copy(made[0], tmp_path)
    yield base
    base.engine.dispose()


@pytest.fixture
def filled(made, tmp_path):
    base = Copy(made[1], tmp_path)
    yield base
    base.engine.dispose()


def says(lines, condition) -> str:
    """yes or no, as the line of a condition says it."""
    [line] = [line for line in lines if line[5:].startswith(condition)]
    return line[:4].strip()


def floors_of(path) -> dict[str, int]:
    c = sqlite3.connect(path)
    try:
        return dict(c.execute("SELECT kind, last_id FROM fitness_writer"))
    finally:
        c.close()


CONDITIONS = (move.SCHEMA, move.UNMOVED, move.ALONE, move.OWNER, move.RIGHTS, move.ROOM)


# ---------------------------------------------------------------- check

def test_check_says_yes_to_each_condition_of_a_fresh_database_and_changes_nothing(bare):
    before, held = bare.dump(), bare.path.read_bytes()
    status, lines = bare.check()
    assert status == 0
    assert [says(lines, condition) for condition in CONDITIONS] == ["yes"] * 6
    assert lines[-1] == "Next: python -m app.move move --writer NAME"
    assert set(weight_store.TABLES) == {*ROWS, "note"}
    for kind in weight_store.TABLES:
        assert f"     {kind} 0" in lines
    assert bare.dump() == before and bare.path.read_bytes() == held


def test_check_gives_a_filled_database_s_floors_and_changes_nothing(filled):
    before = filled.dump()
    status, lines = filled.check()
    assert status == 0
    for n, kind in enumerate(ROWS, start=1):
        assert f"     {kind} {10 * n}" in lines
    assert filled.dump() == before and floors_of(filled.path) == {}


def test_a_database_no_migration_has_run_on_is_refused(tmp_path):
    path = tmp_path / "empty.db"
    sqlite3.connect(path).close()
    engine = db.make_engine(address(path))
    try:
        for status, lines in (move.check(engine), move.move(engine, writer=WRITER)):
            assert status == 1 and says(lines, move.SCHEMA) == "no"
            assert any("no migration has run on it" in line for line in lines)
        assert dump(path) == ["BEGIN TRANSACTION;", "COMMIT;"]
    finally:
        engine.dispose()


@pytest.mark.parametrize("statement", ["UPDATE alembic_version SET version_num = '0034'",
                                       "INSERT INTO alembic_version (version_num) VALUES ('0034')",
                                       "DELETE FROM alembic_version"])
def test_a_schema_that_is_not_exactly_the_last_migration_is_refused(filled, statement):
    run(filled.path, statement)
    before = filled.dump()
    for status, lines in (filled.check(), filled.move()):
        assert status == 1 and says(lines, move.SCHEMA) == "no"
        assert {says(lines, unasked) for unasked in (move.OWNER, move.RIGHTS, move.ROOM)} == {"no"}
    assert filled.dump() == before


def test_a_later_migration_is_refused_until_the_code_names_it(filled, tmp_path, monkeypatch):
    """The last migration is read from migrations/, never written in the command: a scratch copy gains one."""
    monkeypatch.setattr(sys, "path", list(sys.path))  # migrations/env.py puts its own folder first
    later = tmp_path / "later" / "migrations"
    shutil.copytree(ROOT / "migrations", later, ignore=shutil.ignore_patterns("__pycache__"))
    newest = weight_store.REVISIONS[-1]
    (later / "versions" / "9001_later.py").write_text(
        f'revision = "9001"\ndown_revision = "{newest}"\n\n\ndef upgrade():\n    pass\n', encoding="utf-8")
    monkeypatch.setattr(move, "MIGRATIONS", later)
    assert filled.check()[0] == 1  # the code has it, the database not
    cfg = alembic_config(address(filled.path))
    cfg.set_main_option("script_location", later.as_posix())
    command.upgrade(cfg, "head")
    before = filled.dump()
    for status, lines in (filled.check(), filled.move()):  # both have it, and the new stores do not name it
        assert status == 1 and says(lines, move.SCHEMA) == "no"
    assert filled.dump() == before
    monkeypatch.setattr(weight_store, "REVISIONS", (*weight_store.REVISIONS, "9001"))
    assert filled.check()[0] == 0 and filled.move()[0] == 0


@pytest.mark.parametrize("statement, lost", [("ALTER TABLE weight_reading DROP COLUMN notes", "weight_reading.notes"),
                                             ("DROP TABLE import_choice", "import_choice.id")])
def test_a_table_or_a_column_that_is_not_there_is_named(filled, statement, lost):
    run(filled.path, statement)
    before = filled.dump()
    for status, lines in (filled.check(), filled.move()):
        assert status == 1 and says(lines, move.SCHEMA) == "no"
        assert f"       not in the database: {lost}" in lines
    assert filled.dump() == before


# ---------------------------------------------------------------- the move

def test_a_move_switches_all_six_and_a_second_one_says_so_and_changes_nothing(filled):
    status, lines = filled.move()
    assert status == 0 and "Moved. All 6 areas are on the new stores." in lines
    assert floors_of(filled.path) == {**dict.fromkeys(weight_store.TABLES, 0),
                                      **{kind: 10 * n for n, kind in enumerate(ROWS, start=1)}}
    moved = filled.dump()
    status, again = filled.move()
    assert status == 0 and "already made" in again[0]
    status, checked = filled.check()
    assert status == 1 and says(checked, move.UNMOVED) == "no" and WRITER in checked[-1]
    status, other = filled.move("stores-2")
    assert status == 1 and other[-1] == "Nothing was moved."
    assert all(any(line.strip().startswith(f"{kind} has switched, to {WRITER}") for line in other)
               for kind in weight_store.TABLES)
    assert filled.dump() == moved


def test_a_second_move_says_what_does_not_hold_now_and_changes_nothing(filled):
    assert filled.move()[0] == 0
    assert not any("does not hold" in line for line in filled.move()[1])
    run(filled.path, "UPDATE alembic_version SET version_num = '0034'")
    before = filled.dump()
    status, lines = filled.move()
    assert status == 0 and "already made" in lines[0] and "This does not hold now:" in lines
    assert says(lines, move.SCHEMA) == "no" and "       the database is at 0034" in lines
    assert not any(move.UNMOVED in line for line in lines)  # that it has moved is what was asked for
    assert filled.dump() == before


def test_a_move_says_what_it_checked_and_whose_sessions_it_left_out(filled, monkeypatch):
    alone = move._alone
    monkeypatch.setattr(move, "sessions", lambda c: [("monitor", "role monitor, application watch, age hidden")])
    monkeypatch.setattr(move, "_alone", lambda c, not_ours: alone(Sent(), not_ours))
    status, lines = filled.move(not_ours="monitor")
    assert status == 0 and lines[0] == "Database: SQLite, this.db"
    assert [says(lines, condition) for condition in CONDITIONS] == ["yes"] * 6
    assert "       left out, as you named the role: role monitor, application watch, age hidden" in lines
    assert any("pooler" in line for line in lines) and "     goal 80" in lines


def test_the_move_leaves_what_the_six_activations_leave(filled, tmp_path):
    """The same database, whole: the one command and the three functions the tests and evals use share one switch."""
    path = tmp_path / "by-hand.db"
    shutil.copyfile(filled.path, path)
    assert filled.move()[0] == 0
    floors = floors_of(filled.path)
    engine = db.make_engine(address(path))
    try:
        weight_store.activate(engine, writer=WRITER, historical_max=floors["bodyweight"])
        measure_store.activate(engine, writer=WRITER, historical_max=floors["measurement"])
        for domain, (_, _, kinds) in fitness_store.DOMAINS.items():
            fitness_store.activate(engine, domain, writer=WRITER, historical_max={k: floors[k] for k in kinds})
    finally:
        engine.dispose()
    assert filled.dump() == dump(path)


def test_the_move_carries_an_unexpired_write_key_as_a_receipt_with_no_answer(filled):
    assert filled.move()[0] == 0
    c = sqlite3.connect(filled.path)
    try:
        assert c.execute("SELECT key, answer, fingerprint FROM fitness_receipt").fetchall() == [
            (weight_store.receipt_key("fresh"), None, None)]
        assert c.execute("SELECT count(*) FROM write_key").fetchone() == (0,)
    finally:
        c.close()


def test_the_kept_answers_are_never_read_and_the_keys_are_carried_together(filled):
    run(filled.path, *("INSERT INTO write_key(user_id,key,function,fingerprint,answer,created_at) VALUES "
                       f"(1,'more-{n}','log','f','{{}}','2026-12-17 02:00:00')" for n in range(5)))
    sent = []
    event.listen(filled.engine, "before_cursor_execute", lambda conn, cur, statement, *rest: sent.append(statement))
    assert filled.move()[0] == 0
    assert not any("answer" in x for x in sent if x.startswith("SELECT") and "FROM write_key" in x)
    assert sum(x.startswith("INSERT INTO fitness_receipt") for x in sent) == 1
    c = sqlite3.connect(filled.path)
    assert c.execute("SELECT count(*) FROM fitness_receipt").fetchone() == (6,)
    c.close()


@pytest.mark.parametrize("function, sent", [("log", {"kind": "bodyweight", "details": {"kg": 77}}),
                                            ("log", {"kind": "food", "details": {"entries": [
                                                {"description": "Dal", "kcal": 310}]}}),
                                            ("set_goal", {"kind": "bodyweight", "target_value": 70,
                                                          "target_date": "2027-03-31", "start_value": 80})])
def test_a_call_sent_again_after_the_move_writes_nothing(filled, make_client, function, sent):
    """The assistant's own door, the same call with the same key: once on the site as it was, once on the moved one."""
    token, sent = sign(claims(sub="before"), seed=False), {**sent, "key": "before-and-after-1"}
    writers = {setting: WRITER for _, _, setting in weight_store.DOMAINS}
    previous = config.get_settings()
    try:
        client = make_client(database_url=address(filled.path))
        consent.agree(1, consent.BOXES)
        assert "error" not in call(client, token, function, **sent)
        db.dispose()
        assert filled.move()[0] == 0
        moved = {row for row in filled.dump() if not row.startswith(('INSERT INTO "call_log"', 'INSERT INTO "user"'))}
        client = make_client(database_url=address(filled.path), rebuild_enabled=True, **writers)
        assert call(client, token, function, **sent)["error"] == "already_done"
        again = {row for row in filled.dump() if not row.startswith(('INSERT INTO "call_log"', 'INSERT INTO "user"'))}
        assert again == moved
    finally:
        db.dispose()
        config.use_settings(previous)


def test_every_old_table_takes_no_insert_and_no_update_after_the_move(filled):
    run(filled.path, "INSERT INTO lift_set(session_id,exercise_id,set_number,weight_kg,reps) VALUES (30,1,1,60,5)",
        "INSERT INTO athlete_context_permission(user_id,retain,share) VALUES (1,1,0)",
        "INSERT INTO athlete_context_record(user_id,id,revision) VALUES (1,'a1',1)",
        "INSERT INTO athlete_context_version(user_id,record_id,revision,payload) VALUES (1,'a1',1,'{}')",
        "INSERT INTO athlete_context_receipt(user_id,operation,key_hash,record_id,revision) "
        "VALUES (1,'save','h','a1',1)")
    assert filled.move()[0] == 0
    c = sqlite3.connect(filled.path)
    try:
        for table in move.RETIRED:
            column = c.execute(f"PRAGMA table_info({table})").fetchone()[1]
            assert c.execute(f"SELECT count(*) FROM {table}").fetchone() == (1,), table  # a row to try it on
            for statement in (f"INSERT INTO {table} ({column}) VALUES (1)", f"UPDATE {table} SET {column} = {column}"):
                with pytest.raises(sqlite3.DatabaseError, match="retired"):
                    c.execute(statement)
    finally:
        c.close()


def test_a_part_made_move_is_refused_by_name_and_left_as_it_is(filled):
    weight_store.activate(filled.engine, writer=WRITER, historical_max=900)
    measure_store.activate(filled.engine, writer=WRITER, historical_max=900)
    before = filled.dump()
    for status, lines in (filled.check(), filled.move()):
        assert status == 1 and says(lines, move.UNMOVED) == "no"
        said = "\n".join(lines)
        assert f"bodyweight has switched, to {WRITER}" in said and f"measurement has switched, to {WRITER}" in said
        assert "not switched: lift_session, cardio_entry, climb, saved_food, food_entry, goal, routine, program, note" \
            in said
        assert "a person looks first" in said
    assert filled.dump() == before


def test_every_kind_switched_but_not_all_to_one_writer_is_a_refusal(filled):
    assert filled.move()[0] == 0
    run(filled.path, "UPDATE fitness_writer SET writer = 'stores-2' WHERE kind = 'note'")
    before = filled.dump()
    for writer in (WRITER, "stores-2"):
        status, lines = filled.move(writer)
        assert status == 1 and "a person looks first" in "\n".join(lines)
    assert filled.dump() == before


# ---------------------------------------------------------------- all of it or none

class Cut(Exception):
    pass


@pytest.mark.parametrize("last", NAMES)
def test_a_fault_after_any_area_leaves_the_database_whole_as_it_was(filled, monkeypatch, last):
    before, switch, done = filled.dump(), weight_store.switch, []

    def cut(c, area, *rest):
        switch(c, area, *rest)
        done.append(area.name)
        if area.name == last:
            assert c.scalar(text("SELECT count(*) FROM sqlite_master WHERE type = 'trigger'"))  # it had begun
            raise Cut

    monkeypatch.setattr(weight_store, "switch", cut)
    with pytest.raises(Cut):
        filled.move()
    assert done == NAMES[:NAMES.index(last) + 1]
    assert filled.dump() == before
    monkeypatch.undo()
    monkeypatch.setattr(db, "utcnow", lambda: NOW)
    assert filled.move()[0] == 0  # and it can be made after


def test_a_process_that_dies_half_way_leaves_the_database_whole_as_it_was(filled):
    """No exception and no rollback: the process is gone, and the next to open the file finds it as it was."""
    before = filled.dump()
    code = """
import os, sys
from app import db, move, weight_store
switch = weight_store.switch
def die(c, area, *rest):
    switch(c, area, *rest)
    if area.name == "food":
        os._exit(9)
weight_store.switch = die
move.move(db.make_engine(sys.argv[1]), writer="stores-1")
"""
    ended = subprocess.run([sys.executable, "-B", "-c", code, address(filled.path)], cwd=ROOT, capture_output=True,
                           timeout=120)
    assert ended.returncode == 9, ended.stderr.decode(errors="replace")[-2000:]
    assert filled.dump() == before


def test_a_move_a_site_could_not_start_on_is_rolled_back(filled, monkeypatch):
    before, seen = filled.dump(), []

    def refuse(connection, chosen):
        seen.append((connection.scalar(text("SELECT count(*) FROM fitness_writer")), chosen))
        raise weight_store.WrongWriter("No.")

    monkeypatch.setattr(weight_store, "verify", refuse)
    with pytest.raises(weight_store.WrongWriter):
        filled.move()
    [(rows, chosen)] = seen  # asked on the same connection, before the commit, with the settings the site would have
    assert rows == len(weight_store.TABLES) and chosen.rebuild_enabled
    assert {getattr(chosen, setting) for _, _, setting in weight_store.DOMAINS} == {WRITER}
    assert filled.dump() == before


def test_the_conditions_are_read_again_under_the_lock(filled, monkeypatch):
    """Another move that commits between the first look and the lock is seen: this one adds nothing to it."""
    opened = weight_store.exclusive

    def later(engine, tables):
        monkeypatch.setattr(weight_store, "exclusive", opened)
        other = db.make_engine(address(filled.path))
        weight_store.activate(other, writer="stores-2", historical_max=900)
        other.dispose()
        return opened(engine, tables)

    monkeypatch.setattr(weight_store, "exclusive", later)
    status, lines = filled.move()
    assert status == 1 and "bodyweight has switched, to stores-2" in "\n".join(lines)
    assert floors_of(filled.path) == {"bodyweight": 900}


def test_the_lock_is_the_first_statement_of_the_move_s_transaction(filled):
    sent = []
    event.listen(filled.engine, "before_cursor_execute", lambda conn, cur, statement, *rest: sent.append(statement))
    with weight_store.exclusive(filled.engine, move.LOCKED):
        assert [x for x in sent if x != "SELECT 1"] == ["BEGIN EXCLUSIVE"]
        other = sqlite3.connect(filled.path, timeout=0)
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            other.execute("SELECT count(*) FROM bodyweight").fetchone()
        other.close()


# ---------------------------------------------------------------- the floors

def version_of(name, entry_id) -> str:
    return (f"INSERT INTO entry_version(user_id,kind,entry_id,created_at,by,why,before) VALUES (1,'{name}',{entry_id},"
            "'2026-12-13 08:00:00','web','edit','{}')")


@pytest.mark.parametrize("kind", ROWS)
def test_a_floor_is_the_highest_id_the_database_can_show_for_a_kind(filled, kind):
    old = move.KINDS[kind].__tablename__
    top = 10 * (list(ROWS).index(kind) + 1)
    with filled.engine.connect() as c:
        assert move.look(c).floors[kind] == top
    run(filled.path, f"DELETE FROM {old}", ROWS[kind].format(id=170 + top))  # one a day, or one a person
    with filled.engine.connect() as c:
        assert move.look(c).floors[kind] == 170 + top
    # an edited row, then the row deleted: the version kept of it still shows its id
    run(filled.path, version_of(old, 170 + top), f"DELETE FROM {old} WHERE id = {170 + top}")
    others = {k: 10 * n for n, k in enumerate(ROWS, start=1) if k != kind}
    assert filled.move()[0] == 0
    floors = floors_of(filled.path)
    assert floors[kind] == 170 + top and {k: floors[k] for k in others} == others


def test_a_row_the_new_table_already_holds_raises_the_floor(filled):
    run(filled.path, """INSERT INTO weight_reading(id,user_id,date,zone,kg,original_value,original_unit,logged_by,
        dedupe_key,revision,created_at,updated_at) VALUES (432,1,'2026-12-12','UTC',75,'75','kg','web','x',1,
        '2026-12-12 08:00:00','2026-12-12 08:00:00')""")
    assert filled.move()[0] == 0
    assert floors_of(filled.path)["bodyweight"] == 432


@pytest.mark.parametrize("new_id, ok", [(3, False), (10, False), (11, True)])
def test_a_new_table_with_an_id_the_old_one_may_have_given_is_refused(filled, new_id, ok):
    run(filled.path, f"""INSERT INTO weight_reading(id,user_id,date,zone,kg,original_value,original_unit,logged_by,
        dedupe_key,revision,created_at,updated_at) VALUES ({new_id},1,'2026-12-12','UTC',75,'75','kg','web','x',1,
        {STAMP})""")
    before = filled.dump()
    status, lines = filled.check()
    assert status == (0 if ok else 1) and says(lines, move.ROOM) == ("yes" if ok else "no")
    said = f"       bodyweight: weight_reading already holds id {new_id}, and bodyweight gave ids up to 10"
    assert (said in lines) is not ok
    assert filled.move()[0] == (0 if ok else 1) and (filled.dump() == before) is not ok


@pytest.mark.parametrize("new_id, ok", [(42, False), (43, True)])
def test_an_old_entry_that_is_gone_but_for_a_version_still_owns_its_id(filled, new_id, ok):
    """SQLite, where no sequence remembers it: the old weigh-in 42 was deleted for good and its version is kept."""
    run(filled.path, """INSERT INTO entry_version(user_id,kind,entry_id,created_at,by,why,before)
        VALUES (1,'bodyweight',42,'2026-12-13 08:00:00','web','edit','{}')""",
        f"""INSERT INTO weight_reading(id,user_id,date,zone,kg,original_value,original_unit,logged_by,
        dedupe_key,revision,created_at,updated_at) VALUES ({new_id},1,'2026-12-12','UTC',90,'90','kg','web','x',1,
        {STAMP})""")
    status, lines = filled.move()
    assert status == (0 if ok else 1), lines
    assert (f"       bodyweight: weight_reading already holds id {new_id}, and bodyweight gave ids up to 42" in lines) is not ok


NAMED = {
    "entry_version": "INSERT INTO entry_version(user_id,kind,entry_id,created_at,by,why,before) "
                     "VALUES (1,'food_entry',640,'2026-12-13 08:00:00','web','edit','{}')",
    "fitness_revision": "INSERT INTO fitness_revision(user_id,kind,entry_id,created_at,by,why,before) "
                        "VALUES (1,'food_entry',640,'2026-12-13 08:00:00','web','edit','{}')",
    "plan_change": "INSERT INTO plan_change(user_id,kind,entry_id,on_date,field,created_at) "
                   "VALUES (1,'food_entry',640,'2026-12-13','status','2026-12-13 08:00:00')",
    "import_item": "INSERT INTO import_item(user_id,batch_id,part,occurrence,content,outcome,kind,entry_id,revision) "
                   "VALUES (1,1,0,1,'c','written','food_entry',640,1)",
}


@pytest.mark.parametrize("table", NAMED)
def test_every_row_that_names_an_entry_raises_its_kind_s_floor(filled, table):
    assert {t.name for t in move.NAMING} == set(NAMED)
    run(filled.path, NAMED[table])
    assert filled.move()[0] == 0
    floors = floors_of(filled.path)
    assert floors["food_entry"] == 640 and floors["saved_food"] == 60


def test_an_old_table_with_no_sequence_and_a_new_sequence_already_further_on(filled, monkeypatch):
    """PostgreSQL's two rules, on SQLite's rows: the sequences are answered here, and read on a server by the rig."""
    monkeypatch.setattr(filled.engine.dialect, "name", "postgresql")
    monkeypatch.setattr(weight_store, "own_sequence", lambda c, table: None if table == "goal" else f"{table}_id_seq")
    monkeypatch.setattr(weight_store, "reached", lambda c, name: {"routine_id_seq": 95, "fitness_id_program": 900}
                        .get(name, 0))
    with filled.engine.connect() as c:
        floors, room = move._ids(c)
    assert floors["routine"] == 95 and floors["program"] == 900 and floors["bodyweight"] == 10
    assert not room.ok
    assert room.lines == ["goal: goal has no sequence of its own, so the last id it gave cannot be known"]


@pytest.mark.parametrize("last, called, given", [(500, True, 500), (500, False, 499), (1, False, 0)])
def test_a_sequence_not_called_yet_has_given_every_id_before_its_next(last, called, given):
    class Read:
        def exec_driver_sql(self, statement):
            assert statement == "SELECT last_value, is_called FROM public.goal_id_seq"
            return self

        def one(self):
            return last, called

    assert weight_store.reached(Read(), "public.goal_id_seq") == given


def test_notes_whose_old_ids_are_not_numbers_get_floor_0(filled):
    run(filled.path, "INSERT INTO athlete_context_record(user_id,id,revision) VALUES (1,'zzz9',4)")
    assert filled.move()[0] == 0
    assert floors_of(filled.path)["note"] == 0


def test_an_id_range_that_is_used_up_is_refused(filled):
    run(filled.path, version_of("goal", weight_store.LIMIT))
    before = filled.dump()
    for status, lines in (filled.check(), filled.move()):
        assert status == 1 and says(lines, move.ROOM) == "no"
        assert f"       used up: goal: {weight_store.LIMIT}" in lines
    assert filled.dump() == before


# ---------------------------------------------------------------- the site after it

def test_a_site_started_with_the_variables_it_names_writes_new_entries_above_every_old_id(filled):
    status, lines = filled.move()
    assert status == 0
    named = dict(line.strip().split("=", 1) for line in lines if line.startswith("     SPOTTER_"))
    assert len(named) == 7 and set(named.values()) == {"1", WRITER}
    chosen = load_settings(named)
    fields = {setting: getattr(chosen, setting) for _, _, setting in weight_store.DOMAINS}
    previous = config.get_settings()
    try:
        config.use_settings(settings(database_url=address(filled.path), rebuild_enabled=chosen.rebuild_enabled,
                                     **fields))
        consent.agree(1, consent.BOXES)
        ids = {
            "bodyweight": services.log_bodyweight(1, {"kg": 75}, "web")["id"],
            "measurement": services.log_measurement(1, {"kind": "waist", "value": 82}, "web")["id"],
            "lift_session": services.log_lifts(1, {"sets": [{"exercise": "Deadlift", "weight_kg": 100, "reps": 5}]},
                                               "web")["id"],
            "climb": context_activity.record_climb(1, on=date(2026, 12, 17), scale="V", grade="V4", attempts=1,
                                                   completed=True, key="after-the-move", approved=True)["id"],
        }
        assert ids == {kind: 10 * (list(ROWS).index(kind) + 1) + 1 for kind in ids}
        assert services.get_log(1, date="2026-12-12", any_date=True)["totals"]["weigh_ins"] == 0  # old rows stay out
    finally:
        db.dispose()
        config.use_settings(previous)


@pytest.mark.parametrize("name", ["", "legacy", "x" * 65, " stores", "stores ", "two\nlines", "caf\u00e9"])
def test_a_name_the_settings_would_not_read_back_is_refused_before_anything_is_opened(name):
    status, lines = move.move(None, writer=name)
    assert status == 1 and lines[-1] == "Nothing was moved."


AFTER = 1_000_000  # above every number an old database gave


def test_a_database_that_holds_an_account_is_not_a_new_one(filled, capsys):
    """--new-after is what a command left standing carries: pointed at the database the site had, it moves nothing."""
    before = filled.dump()
    for status, lines in (filled.check(new_after=AFTER), filled.move(new_after=AFTER)):
        assert status == 1 and says(lines, move.NEW) == "no" and "       accounts in it: 1" in lines
        assert [says(lines, condition) for condition in CONDITIONS] == ["yes"] * len(CONDITIONS)
    assert lines[-1] == "Nothing was moved." and filled.dump() == before
    previous = config.get_settings()
    try:
        config.use_settings(settings(database_url=address(filled.path)))
        assert move.main(["move", "--writer", WRITER, "--new-after", str(AFTER)]) == 1 and "Nothing was moved." in capsys.readouterr().out
        assert filled.dump() == before
    finally:
        db.dispose()
        config.use_settings(previous)
    assert not any(move.NEW in line for line in filled.check()[1])  # asked only when it is said


def test_a_new_database_moves_once_and_the_same_command_does_nothing_when_it_holds_people(bare):
    status, lines = bare.check(new_after=AFTER)
    assert status == 0 and says(lines, move.NEW) == "yes" and lines[-1].endswith(f"--writer NAME --new-after {AFTER}")
    assert bare.move(new_after=AFTER)[0] == 0 and set(floors_of(bare.path).values()) == {AFTER}
    run(bare.path, f"""INSERT INTO user (id,provider,subject,time_zone,created_at,updated_at,last_seen_at)
        VALUES (1,'workos','first','UTC',{STAMP},'2026-12-12 08:00:00')""")
    held = bare.dump()
    status, again = bare.move(new_after=AFTER)
    assert status == 0 and "already made" in again[0] and not any(move.NEW in line for line in again)
    assert bare.dump() == held


def test_an_account_that_comes_between_the_two_looks_is_found_under_the_lock(bare, monkeypatch):
    real, looks = move.look, []

    def look(c, **kwargs):
        if looks:
            c.exec_driver_sql(f"""INSERT INTO user (id,provider,subject,time_zone,created_at,updated_at,last_seen_at)
                VALUES (1,'workos','first','UTC',{STAMP},'2026-12-12 08:00:00')""")
        looks.append(1)
        return real(c, **kwargs)

    before = bare.dump()
    monkeypatch.setattr(move, "look", look)
    assert bare.move(new_after=AFTER)[0] == 1 and len(looks) == 2 and bare.dump() == before


@pytest.mark.parametrize("sent", ["0", "-5", "1e6", "", "many", "1000000001", "\u0661"])
def test_a_number_that_is_not_one_is_refused_before_anything_is_opened(sent, capsys, monkeypatch):
    monkeypatch.setattr(db, "get_engine", lambda: pytest.fail("the database was opened"))
    with pytest.raises(SystemExit):
        move.main(["move", "--writer", WRITER, f"--new-after={sent}"])
    assert "a whole number from 1 to 1000000000" in capsys.readouterr().err


# ---------------------------------------------------------------- the command line

def test_the_command_checks_and_moves_the_database_the_settings_name(filled, capsys):
    previous = config.get_settings()
    try:
        config.use_settings(settings(database_url=address(filled.path)))
        assert move.main(["check"]) == 0
        said = capsys.readouterr().out
        assert "Database: SQLite, this.db\n" in said and filled.path.parent.as_posix() not in said
        assert floors_of(filled.path) == {}
        assert move.main(["move", "--writer", WRITER]) == 0
        said = capsys.readouterr().out
        assert "start the site now" in said and "There is no way back" in said
        assert f"SPOTTER_REBUILD=1\n     SPOTTER_WEIGHT_WRITER={WRITER}\n" in said
        assert move.main(["move", "--writer", "stores-2"]) == 1
        assert move.main(["check"]) == 1
    finally:
        db.dispose()
        config.use_settings(previous)


def test_no_database_file_is_made_where_there_is_none(tmp_path, capsys):
    previous = config.get_settings()
    try:
        config.use_settings(settings(database_url=address(tmp_path / "none.db")))
        for argv in (["check"], ["move", "--writer", WRITER]):
            assert move.main(argv) == 1
        assert "no such database file" in capsys.readouterr().err
        assert not (tmp_path / "none.db").exists()
    finally:
        db.dispose()
        config.use_settings(previous)


SECRET = "postgresql+psycopg://keeper:open-sesame@db.internal.example:5433/live?application_name=hushed"


@pytest.mark.parametrize("fault", [OperationalError("SELECT 1", {}, OSError(f"could not connect to {SECRET}")),
                                   ValueError(SECRET)])
def test_no_part_of_the_address_but_its_kind_and_name_is_printed(monkeypatch, capsys, fault):
    """No connection is opened: the look itself is replaced, by one that fails with the address in its text."""
    def broken(engine):
        raise fault

    previous = config.get_settings()
    monkeypatch.setattr(move, "_reading", broken)
    try:
        config.use_settings(settings(database_url=SECRET))
        for argv in (["check"], ["move", "--writer", WRITER]):
            assert move.main(argv) == 1
        said = "".join(capsys.readouterr())
        assert "FAILED" in said
        for part in ("open-sesame", "keeper", "db.internal", "5433", "hushed"):
            assert part not in said
    finally:
        db.dispose()
        config.use_settings(previous)


# ---------------------------------------------------------------- PostgreSQL's half, as far as no server can show it

class Sent:
    """Stands in for a PostgreSQL connection: it keeps each statement and answers from a list."""

    def __init__(self, *answers):
        from sqlalchemy.dialects import postgresql
        self.dialect, self.statements, self.answers = postgresql.dialect(), [], list(answers)

    def begin(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def exec_driver_sql(self, statement):
        self.statements.append(statement)

    def scalar(self, statement, parameters=None):
        self.statements.append(str(statement))
        return self.answers.pop(0)


def test_a_sequence_is_moved_by_a_restart_a_rollback_undoes():
    c = Sent("fitness_id_goal", 41)
    weight_store.seed(c, "goal", 7)
    assert c.statements[-1] == "ALTER SEQUENCE fitness_id_goal RESTART WITH 42"
    assert not any("setval" in statement for statement in c.statements)


class Counters(Sent):
    """A schema with these sequences, one of them already past the number and one with a name that needs quotes."""
    reached = {"call_log_id_seq": (7, True), '"Odd name"': (1, False), "user_id_seq": (9_000, True)}

    def scalars(self, statement, parameters=None):
        return [name.strip('"') for name in self.reached]

    def exec_driver_sql(self, statement):
        super().exec_driver_sql(statement)
        return SimpleNamespace(one=lambda: self.reached[statement.split(" FROM ")[1]])


def test_every_sequence_of_a_new_database_begins_after_the_number_and_none_goes_back():
    c = Counters()
    move._begin_after(c, 5_000)
    assert [x for x in c.statements if x.startswith("ALTER")] == [
        "ALTER SEQUENCE call_log_id_seq RESTART WITH 5001", 'ALTER SEQUENCE "Odd name" RESTART WITH 5001',
        "ALTER SEQUENCE user_id_seq RESTART WITH 9001"]


@pytest.mark.parametrize("last, accounts, least, wrong", [
    (5_000, (5_001, False), None, 0), (5_400, (5_020, True), 5_001, 0), (4_999, (5_001, False), None, 1),
    (5_000, (12, True), None, 1), (5_000, (5_020, True), 3, 1), (0, (1, False), None, 2)])
def test_a_database_moved_before_says_whether_its_numbers_began_after(last, accounts, least, wrong):
    """The highest floor of its kinds, the account sequence's last_value and is_called, and the lowest account."""
    c = Sent(last, least, "public.user_id_seq")
    c.exec_driver_sql = lambda statement: SimpleNamespace(one=lambda: accounts)
    said = move._began_after(c, 5_000)
    assert (said.ok, len(said.lines)) == (not wrong, wrong), said


@pytest.mark.parametrize("sent", [None, AFTER])
def test_the_move_begins_every_number_after_the_one_sent_and_only_then(bare, monkeypatch, sent):
    """On the connection that switches the stores, once, after they switched: one transaction, all of it or none."""
    begun, real = [], move._begin_after
    monkeypatch.setattr(move, "_begin_after", lambda c, after: begun.append(
        (after, c.scalar(select(func.count()).select_from(weight_store.writer)))) or real(c, after))
    assert bare.move(new_after=sent)[0] == 0
    assert begun == ([] if sent is None else [(AFTER, len(weight_store.TABLES))])


def test_a_new_database_whose_numbers_cannot_be_begun_there_is_not_moved(bare, monkeypatch):
    before, no = bare.dump(), move.Condition(False, move.COUNTERS, ["not its own: user_id_seq of another"])
    monkeypatch.setattr(move, "_movable", lambda c: no)
    for status, lines in (bare.check(new_after=AFTER), bare.move(new_after=AFTER)):
        assert status == 1 and says(lines, move.COUNTERS) == "no"
    assert bare.dump() == before and bare.move()[0] == 0  # without the number it is not asked


class Elsewhere(Sent):
    def execute(self, statement, parameters):
        assert parameters == {"names": sorted(Base.metadata.tables)}
        return [SimpleNamespace(nspname="public", ours="owner", names="goal, user")]


def test_tables_in_another_schema_than_a_new_one_would_go_to_are_a_no(bare, monkeypatch):
    [line] = move._apart(Elsewhere())
    assert line == "in schema public, and this session makes a new one in schema owner: goal, user"
    before = bare.dump()
    monkeypatch.setattr(move, "_apart", lambda c: [line])
    for status, lines in (bare.check(), bare.move()):
        assert status == 1 and says(lines, move.SCHEMA) == "no" and f"       {line}" in lines
    assert bare.dump() == before


def test_a_name_the_other_role_would_not_find_is_a_missing_right():
    class Paths(Sent):
        def execute(self, statement, parameters):
            assert parameters == {"role": "site", "names": ["goal", "user"]}  # each table once, and no column's own
            return [SimpleNamespace(name="goal", first="sam"), SimpleNamespace(name="user", first=None)]

    assert move._hidden(Paths(), "site", [("table", "goal", None, "SELECT"), ("table", "goal", None, "INSERT"),
                                          ("table", "user", None, "SELECT"), ("sequence", "user", "id", "USAGE")]) == [
        move.Missing("table", "goal", "its place, taken by one in schema sam"),
        move.Missing("table", "user", "a schema of its search_path that holds it")]


WARNED = "No account was ever made in it."


def test_the_last_account_number_is_printed(filled):
    lines = filled.check()[1]
    assert "The last account number it gave: 1" in lines and not any(line.startswith(WARNED) for line in lines)


def test_an_empty_database_moved_without_the_number_is_warned_of(bare):
    lines = bare.check()[1]
    assert "The last account number it gave: 0" in lines
    assert any(line.startswith(WARNED) and "--new-after" in line for line in lines)
    assert not any(line.startswith(WARNED) for line in bare.check(new_after=AFTER)[1])


def test_a_deleted_account_s_number_counts_where_the_server_keeps_it():
    assert move._accounts(Sent(3, '"user_id_seq"', 41), AFTER) == ["The last account number it gave: 41"]
    assert move._accounts(Sent(None, '"user_id_seq"', None), AFTER) == ["The last account number it gave: 0"]


def test_a_new_database_s_accounts_are_locked_before_the_stores(bare, monkeypatch):
    asked, real = [], weight_store.exclusive
    monkeypatch.setattr(weight_store, "exclusive", lambda engine, tables: asked.append(tables) or real(engine, tables))
    assert bare.move(new_after=AFTER)[0] == 0
    assert asked == [("user", *move.LOCKED)]


def test_a_database_moved_without_the_number_is_a_no_with_it(bare):
    assert bare.move()[0] == 0
    held = bare.dump()
    for status, lines in (bare.check(new_after=AFTER), bare.move(new_after=AFTER)):
        assert status == 1 and says(lines, move.BEGAN) == "no"
        assert any("do not begin after 1000000" in line for line in lines), lines
    assert bare.dump() == held and bare.move()[0] == 0


def test_the_locks_are_one_statement_in_one_order_with_no_limit_on_a_long_read():
    with weight_store.exclusive(Sent(), move.LOCKED) as c:
        *limits, lock = c.statements
    assert limits == ["SET LOCAL lock_timeout = 10000", "SET LOCAL statement_timeout = 0"]
    assert lock == ("LOCK TABLE fitness_writer, bodyweight, measurement, lift_session, lift_set, cardio_entry, "
                    "context_climb, saved_food, food_entry, goal, routine, program, athlete_context_record, "
                    "athlete_context_version, athlete_context_receipt, athlete_context_permission, entry_version, "
                    "write_key IN ACCESS EXCLUSIVE MODE")


def test_a_role_that_does_not_own_the_old_tables_is_told_so_before_a_sequence_is_read(filled, monkeypatch):
    """On PostgreSQL such a role may not read an old sequence, so the floors must not be asked for."""
    before = filled.dump()
    monkeypatch.setattr(move, "_owner", lambda c: move.Condition(False, move.OWNER, ["not owned: goal"]))
    monkeypatch.setattr(move, "_ids", lambda c: pytest.fail("a floor was read"))
    for status, lines in (filled.check(), filled.move()):
        assert status == 1 and says(lines, move.OWNER) == "no" and says(lines, move.ROOM) == "no"
        assert "       not owned: goal" in lines
    assert filled.dump() == before


class Signs(Sent):
    """Answers the one question _sign_in asks, and nothing missing."""

    def __init__(self, may, theirs):
        super().__init__()
        self.row = SimpleNamespace(may=may, ours="public", theirs=theirs)

    def execute(self, statement, parameters):
        assert parameters == {"role": "site"}
        return SimpleNamespace(one_or_none=lambda: self.row)


@pytest.mark.parametrize("may, theirs, wrong", [
    (True, None, None), (True, "public", None), (False, None, "it may not log in"),
    (True, "other", "its search_path is other, and this session's is public: it may see other tables")])
def test_a_role_that_cannot_log_in_or_looks_elsewhere_is_a_no(monkeypatch, may, theirs, wrong):
    monkeypatch.setattr(move, "missing_rights", lambda c, role=None: [])
    rights = move._rights(Signs(may, theirs), "site")
    assert rights.ok is (wrong is None) and rights.lines == ["asked for role site", *([wrong] if wrong else [])]


def test_the_database_and_the_schema_are_named_as_the_server_names_them():
    class Named(Sent):
        def execute(self, statement):
            assert str(statement) == "SELECT current_database(), current_schema()"
            return SimpleNamespace(one=lambda: ("other", "fitness"))

    assert move._where(Named()) == "Database: PostgreSQL, other, schema fitness"


def test_the_rights_asked_for_come_from_the_tables_the_code_names():
    asked = {}
    for what, name, column, right in move.wanted_rights():
        asked.setdefault((what, name, column), set()).add(right)
    every = {"SELECT", "INSERT", "UPDATE", "DELETE"}
    for table in Base.metadata.sorted_tables:
        wanted = ({"SELECT"} if table.name == "fitness_writer" else
                  {"SELECT", "DELETE"} if table.name in move.RETIRED else every)
        assert asked[("table", table.name, None)] == wanted, table.name
    assert asked[("table", "import_batch", None)] == every  # import_store is loaded
    assert asked[("table", "alembic_version", None)] == {"SELECT"}
    assert asked[("database", "", None)] == {"CONNECT"} and asked[("schema", "", None)] == {"USAGE"}
    for kind in weight_store.TABLES:
        assert asked[("sequence", f"fitness_id_{kind}", None)] == {"USAGE"}
    owned = {name for what, name, column in asked if what == "sequence" and column}
    assert {"user", "call_log", "activity_set", "fitness_revision"} <= owned
    assert not owned & set(move.RETIRED) and "weight_reading" not in owned


def test_the_command_alone_knows_every_table_the_migrations_make(made):
    """In a process that has loaded nothing else, as /ready or a shell would: the rights are asked for each of them."""
    code = "from app import move; print(*{row[1] for row in move.wanted_rights() if row[0] == 'table'})"
    asked = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    c = sqlite3.connect(made[0])
    tables = {name for (name,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' "
                                            "AND name NOT LIKE 'sqlite_%'")}
    c.close()
    assert set(asked.stdout.split()) == tables, asked.stderr[-2000:]


def test_another_session_is_a_refusal_unless_its_role_is_the_one_left_out(monkeypatch):
    found = [("site", f"role site, application uvicorn, {move._age(12_060)}"),
             ("monitor", f"role monitor, application not named, {move._age(None)}")]
    monkeypatch.setattr(move, "sessions", lambda c: found)
    alone = move._alone(Sent(), "monitor")
    assert not alone.ok and "role site, application uvicorn, connected 3 h 21 min" in alone.lines
    assert "left out, as you named the role: role monitor, application not named, age hidden" in alone.lines
    assert any("pooler" in line for line in alone.lines)
    found.pop(0)
    assert move._alone(Sent(), "monitor").ok and not move._alone(Sent(), None).ok
