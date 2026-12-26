"""The old side is gone (contract figures-phase-2, section A, S5): migration 0038, which drops the 16 tables of before the
move once each of their rows is known to be in the new stores, and the site after it, which reads no writer's name.

The databases are SQLite files of the test's own. What 0038 does on PostgreSQL is tried there (report/S5.md). Synthetic data
only; no network."""

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import make_url, select
from starlette.testclient import TestClient

from app import config, db, exercises, services, web, weight_store
from app.main import create_app
from app.models import Base, User, user_tables
from app.services import account, consent
from migrations import old_v1
from tests.conftest import alembic_config, new_database, settings
from tests.live import brought_in
from tests.test_web import only_user, plant_session, seam, session_of, sign_in, web_client  # noqa: F401 - fixtures

NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
AT = "2026-12-17 11:00:00.000000"
DAY = "2026-12-01"
ENTRY = f"'web','old','{AT}','{AT}'"  # logged_by, dedupe_key, created_at, updated_at
NOTE = "0" * 32
# A row of each old table for one person, and its own in the new stores: the same number and the same owner. {n} is both.
OLD = {
    "bodyweight": "INSERT INTO bodyweight (id,user_id,date,kg,logged_by,dedupe_key,created_at,updated_at) "
                  f"VALUES ({{n}},{{n}},'{DAY}',80,{ENTRY})",
    "measurement": "INSERT INTO measurement (id,user_id,date,kind,value,unit,logged_by,dedupe_key,created_at,updated_at) "
                   f"VALUES ({{n}},{{n}},'{DAY}','waist',84,'cm',{ENTRY})",
    "lift_session": "INSERT INTO lift_session (id,user_id,date,notes,logged_by,dedupe_key,created_at,updated_at) "
                    f"VALUES ({{n}},{{n}},'{DAY}','',{ENTRY})",
    "lift_set": "INSERT INTO lift_set (id,session_id,exercise_id,set_number,weight_kg,reps) VALUES (7{n},{n},{lift},1,77.5,5)",
    "cardio_entry": "INSERT INTO cardio_entry (id,user_id,date,exercise_id,minutes,notes,logged_by,dedupe_key,created_at,"
                    f"updated_at) VALUES ({{n}},{{n}},'{DAY}',{{run}},41,'',{ENTRY})",
    "context_climb": "INSERT INTO context_climb (id,user_id,on_date,scale,grade,attempts,completed,request_key) "
                     f"VALUES ({{n}},{{n}},'{DAY}','V','V3',2,1,'old')",
    "saved_food": "INSERT INTO saved_food (id,user_id,name,name_key,serving_label,kcal_per_serving,created_at,updated_at) "
                  f"VALUES ({{n}},{{n}},'Roti','roti','1 roti',99,'{AT}','{AT}')",
    "food_entry": "INSERT INTO food_entry (id,user_id,date,meal,description,kcal,source,estimated,saved_food_id,logged_by,"
                  f"dedupe_key,created_at,updated_at) VALUES ({{n}},{{n}},'{DAY}','lunch','Dal',181,'you_said',0,{{n}},{ENTRY})",
    "goal": "INSERT INTO goal (id,user_id,kind,unit,start_value,start_date,direction,status,text,created_at,updated_at) "
            f"VALUES ({{n}},{{n}},'bodyweight','kg',80,'{DAY}','down','open','','{AT}','{AT}')",
    "routine": "INSERT INTO routine (id,user_id,name,name_key,lifts,saved_on,created_at,updated_at) "
               f"VALUES ({{n}},{{n}},'Push','push','[]','{DAY}','{AT}','{AT}')",
    "program": "INSERT INTO program (id,user_id,name,start_on,blocks,created_at,updated_at) "
               f"VALUES ({{n}},{{n}},'Base','{DAY}','[]','{AT}','{AT}')",
    "athlete_context_permission": "INSERT INTO athlete_context_permission (user_id,retain,share) VALUES ({n},1,1)",
    "entry_version": "INSERT INTO entry_version (id,user_id,kind,entry_id,created_at,\"by\",why,before) "
                     f"VALUES (5{{n}},{{n}},'cardio_entry',{{n}},'{AT}','web','edit','{{{{}}}}')",
}
KEPT = f"'web','k',1,'UTC','{AT}','{AT}'"  # logged_by, dedupe_key, revision, zone, created_at, updated_at
NEW = {
    "bodyweight": "INSERT INTO weight_reading (id,user_id,date,kg,original_value,original_unit,logged_by,dedupe_key,revision,"
                  f"zone,created_at,updated_at) VALUES ({{n}},{{n}},'{DAY}',80,'80','kg',{KEPT})",
    "measurement": "INSERT INTO measurement_event (id,user_id,date,kind,mode,value,unit,original_value,original_unit,logged_by,"
                   f"dedupe_key,revision,zone,created_at,updated_at) VALUES ({{n}},{{n}},'{DAY}','waist','total',84,'cm','84',"
                   f"'cm',{KEPT})",
    "lift_session": "INSERT INTO activity_session (id,user_id,date,notes,logged_by,dedupe_key,revision,zone,created_at,"
                    f"updated_at) VALUES ({{n}},{{n}},'{DAY}','',{KEPT})",
    "lift_set": "INSERT INTO activity_set (id,user_id,session_id,exercise_id,set_number,weight_kg,reps) "
                "VALUES (3{n},{n},{n},{lift},1,77.5,5)",
    "cardio_entry": "INSERT INTO activity_cardio (id,user_id,date,exercise_id,minutes,notes,logged_by,dedupe_key,revision,zone,"
                    f"created_at,updated_at) VALUES ({{n}},{{n}},'{DAY}',{{run}},41,'',{KEPT})",
    "context_climb": "INSERT INTO activity_climb (id,user_id,date,scale,grade,attempts,completed,logged_by,dedupe_key,revision,"
                     f"zone,created_at,updated_at) VALUES ({{n}},{{n}},'{DAY}','V','V3',2,1,{KEPT})",
    "saved_food": "INSERT INTO food_saved (id,user_id,name,name_key,serving_label,kcal_per_serving,revision,created_at,"
                  f"updated_at) VALUES ({{n}},{{n}},'Roti','roti','1 roti',99,1,'{AT}','{AT}')",
    "food_entry": "INSERT INTO food_log (id,user_id,date,meal,description,kcal,source,estimated,saved_food_id,logged_by,"
                  f"dedupe_key,revision,zone,created_at,updated_at) VALUES ({{n}},{{n}},'{DAY}','lunch','Dal',181,'you_said',0,"
                  f"{{n}},{KEPT})",
    "goal": "INSERT INTO plan_goal (id,user_id,kind,unit,start_value,start_date,direction,status,text,revision,created_at,"
            f"updated_at) VALUES ({{n}},{{n}},'bodyweight','kg',80,'{DAY}','down','open','',1,'{AT}','{AT}')",
    "routine": "INSERT INTO plan_routine (id,user_id,name,name_key,lifts,saved_on,revision,created_at,updated_at) "
               f"VALUES ({{n}},{{n}},'Push','push','[]','{DAY}',1,'{AT}','{AT}')",
    "program": "INSERT INTO plan_program (id,user_id,name,start_on,blocks,revision,created_at,updated_at) "
               f"VALUES ({{n}},{{n}},'Base','{DAY}','[]',1,'{AT}','{AT}')",
    "athlete_context_permission": "INSERT INTO memory_choice (user_id,keep,share,revision,updated_at) "
                                  f"VALUES ({{n}},1,1,1,'{AT}')",
    "entry_version": "INSERT INTO fitness_revision (id,user_id,kind,entry_id,created_at,\"by\",why,before) "
                     f"VALUES (9{{n}},{{n}},'cardio_entry',{{n}},'{AT}','web','edit','{{{{}}}}')",
}
# The pilot's records had no number the new store could keep: a row of theirs has none of its own.
PILOT = {
    "athlete_context_record": f"INSERT INTO athlete_context_record (user_id,id,text,revision) VALUES ({{n}},'{NOTE}','Sore',1)",
    "athlete_context_version": "INSERT INTO athlete_context_version (user_id,record_id,revision,payload) "
                               f"VALUES ({{n}},'{NOTE}',1,'null')",
    "athlete_context_receipt": "INSERT INTO athlete_context_receipt (user_id,operation,key_hash,record_id,revision) "
                               f"VALUES ({{n}},'create','abc','{NOTE}',1)",
}
GONE = (*OLD, *PILOT)
FLOOR = 500  # the last number each kind had given when the database moved


# ---------------------------------------------------------------- the databases

def _file(url: str) -> Path:
    return Path(make_url(url).database)


def run(url: str, *statements: str) -> None:
    c = sqlite3.connect(_file(url))
    try:
        for statement in statements:
            c.execute(statement)
        c.commit()
    finally:
        c.close()


def ask(url: str, statement: str) -> list:
    c = sqlite3.connect(_file(url))
    try:
        return c.execute(statement).fetchall()
    finally:
        c.close()


def whole(url: str) -> list[str]:
    """Every table, row, index and trigger, as SQL."""
    c = sqlite3.connect(_file(url))
    try:
        return list(c.iterdump())
    finally:
        c.close()


def shape(url: str) -> set:
    """Every table, index and trigger, a table by its lines: sqlite writes its rules in no fixed order."""
    def lines(sql):
        return tuple(sorted(line.strip().rstrip(",").replace('"', "") for line in (sql or "").splitlines()))
    return {(kind, name, lines(sql)) for kind, name, sql in ask(url, "SELECT type, name, sql FROM sqlite_master")}


def tables(url: str) -> set[str]:
    return {name for (name,) in ask(url, "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}


def locks() -> list[str]:
    """What the move left on the old tables, as app/move.py wrote it on SQLite."""
    return [f"CREATE TRIGGER retired_{called}_{what} BEFORE {what} ON {table} "
            f"BEGIN SELECT RAISE(ABORT, 'retired {called} writer'); END"
            for held in old_v1.LOCKS.values() for table, called in held.items() for what in ("INSERT", "UPDATE")]


def person(n: int) -> str:
    return (f"INSERT INTO user (id,provider,subject,time_zone,created_at,updated_at,last_seen_at) "
            f"VALUES ({n},'workos','person-{n}','UTC','{AT}','{AT}','{AT}')")


@pytest.fixture
def at_0037(tmp_path):
    """An empty database at 0037 that never moved, with the exercise list."""
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    new_database(url, "0037")
    for name, kind in (("Deadlift", "lift"), ("Outdoor Run", "cardio")):
        run(url, f"INSERT INTO exercise (key,name,kind,category) "
                 f"VALUES ('{name.lower().replace(' ', '_')}','{name}','{kind}','x')")
    return url


@pytest.fixture
def moved(at_0037):
    """The same, moved, with two people and a row of each old table whose own is in the new stores."""
    [(lift,), (run_,)] = ask(at_0037, "SELECT id FROM exercise ORDER BY id")
    run(at_0037, person(1), person(2), *(sql.format(n=n, lift=lift, run=run_) for n in (1, 2) for sql in
                                         (*OLD.values(), *NEW.values())),
        *(f"INSERT INTO fitness_writer VALUES ('{kind}',1,'stores-1',{FLOOR})" for kind in old_v1.LOCKS), *locks())
    return at_0037


def up(url: str, to: str = "0038") -> None:
    command.upgrade(alembic_config(url), to)


def down(url: str, to: str = "0037") -> None:
    command.downgrade(alembic_config(url), to)


@pytest.fixture
def use(monkeypatch):
    """The process on this database, its clock at NOW."""
    previous = config.get_settings()
    monkeypatch.setattr(db, "utcnow", lambda: NOW)

    def on(url):
        config.use_settings(settings(database_url=url))
        with db.session_scope() as s:
            exercises.sync(s)
    yield on
    db.dispose()
    config.use_settings(previous)


# ---------------------------------------------------------------- up

def test_the_old_tables_go_with_their_locks_and_nothing_else_is_touched(moved):
    before, held = shape(moved), {name: ask(moved, f'SELECT * FROM "{name}"') for name in tables(moved)}
    assert all(held[name] for name in OLD)
    up(moved)
    assert tables(moved) == set(held) - set(GONE) and len(GONE) == 16
    gone = before - shape(moved)
    assert shape(moved) < before
    assert {name for kind, name, _ in gone if kind == "table"} == set(GONE)
    assert sum(kind == "trigger" for kind, *_ in gone) == 30 and not ask(moved, "SELECT * FROM sqlite_master WHERE type = 'trigger'")
    held["alembic_version"] = [("0038",)]
    assert {name: ask(moved, f'SELECT * FROM "{name}"') for name in tables(moved)} == {
        name: rows for name, rows in held.items() if name not in GONE}


@pytest.mark.parametrize("table", GONE)
def test_one_row_the_new_stores_lack_stops_it_and_nothing_changes(moved, table):
    if table in PILOT:
        run(moved, f"DROP TRIGGER retired_{table}_INSERT", PILOT[table].format(n=2))
    else:
        new = re.match(r"INSERT INTO (\w+)", NEW[table])[1]
        run(moved, "PRAGMA foreign_keys=OFF", f"DELETE FROM {new} WHERE user_id = 2")
    before = whole(moved)
    with pytest.raises(RuntimeError, match=rf"Found 1 of {table}, not in .*Nothing was changed\.") as stopped:
        up(moved)
    assert "Sore" not in str(stopped.value) and ";" not in str(stopped.value)  # a count and a table, no other
    assert whole(moved) == before


@pytest.mark.parametrize("change", ["user_id = 1", "id = 77"])
def test_a_row_of_another_owner_or_number_is_not_its_own(moved, change):
    run(moved, "PRAGMA foreign_keys=OFF", "DELETE FROM activity_climb WHERE id = 1",
        f"UPDATE activity_climb SET {change} WHERE id = 2")
    with pytest.raises(RuntimeError, match="Found 2 of context_climb, not in activity_climb"):
        up(moved)


def test_a_version_is_known_by_its_entry_and_its_moment_in_the_store_of_its_kind(moved):
    for number, (kind, table) in enumerate((("bodyweight", "weight_revision"), ("measurement", "measurement_revision")), 90):
        run(moved, f"INSERT INTO entry_version VALUES ({number},1,'{kind}',1,'{AT}','web','edit',NULL,'{{}}')")
        with pytest.raises(RuntimeError, match="Found 1 of entry_version"):
            up(moved)
        run(moved, f"INSERT INTO {table} (user_id,entry_id,revision,at,actor,action,snapshot) "
                   f"VALUES (1,1,1,'{AT}','web','edit','{{}}')")
    up(moved)


def test_the_rows_of_an_account_being_deleted_do_not_count(moved):
    run(moved, "DROP TRIGGER retired_athlete_context_record_INSERT", PILOT["athlete_context_record"].format(n=2),
        "DELETE FROM activity_session WHERE user_id = 2", "DELETE FROM activity_set WHERE user_id = 2")
    with pytest.raises(RuntimeError, match="Found 1 of lift_session, .*1 of lift_set, .*1 of athlete_context_record"):
        up(moved)
    run(moved, f"UPDATE user SET delete_started_at = '{AT}' WHERE id = 2")
    up(moved)
    assert not set(GONE) & tables(moved)


def test_a_table_that_stays_and_points_at_one_that_goes_stops_it(moved):
    """The database is asked, not the models: no model knows of this one."""
    run(moved, "CREATE TABLE beside (id INTEGER PRIMARY KEY, goal_id INTEGER REFERENCES goal (id))")
    before = whole(moved)
    with pytest.raises(RuntimeError, match="beside to goal would point at nothing. Nothing was changed"):
        up(moved)
    assert whole(moved) == before


def test_no_part_of_it_is_written_out_as_sql(at_0037):
    for step, asked in ((command.upgrade, "0037:0038"), (command.downgrade, "0038:0037")):
        with pytest.raises(RuntimeError, match="never as offline SQL"):
            step(alembic_config(at_0037), asked, sql=True)


# ---------------------------------------------------------------- a database that never moved

def test_a_new_database_has_a_counter_for_each_kind_and_goes_down_as_it_came(at_0037):
    before = whole(at_0037)
    up(at_0037)
    assert {kind: tuple(rest) for kind, *rest in ask(at_0037, "SELECT kind, generation, last_id FROM fitness_writer")} == {
        kind: (1, 0) for kind in weight_store.TABLES}
    down(at_0037)
    assert ask(at_0037, "SELECT * FROM fitness_writer") == []
    assert shape(at_0037) == {(k, n, tuple(sorted(x.strip().rstrip(",").replace('"', "") for x in (s or "").splitlines())))
                              for k, n, s in _shape_of(before)}


def _shape_of(dump: list[str]) -> list:
    c = sqlite3.connect(":memory:")
    c.executescript("\n".join(dump))
    return c.execute("SELECT type, name, sql FROM sqlite_master").fetchall()


def test_an_entry_from_before_a_move_that_never_was_stops_it(at_0037):
    run(at_0037, person(1), OLD["goal"].format(n=1))
    before = whole(at_0037)
    with pytest.raises(RuntimeError, match="Found 1 of goal, not in plan_goal"):
        up(at_0037)
    assert whole(at_0037) == before


def test_only_the_kinds_with_no_counter_get_one_and_each_begins_after_the_numbers_given(at_0037):
    run(at_0037, person(1), "INSERT INTO fitness_writer VALUES ('bodyweight',1,'stores-1',40)",
        OLD["goal"].format(n=1).replace("(1,1,", "(33,1,"), f"UPDATE user SET delete_started_at = '{AT}'")
    up(at_0037)
    held = {kind: (name, last) for kind, name, last in ask(at_0037, "SELECT kind, writer, last_id FROM fitness_writer")}
    assert held.pop("bodyweight") == ("stores-1", 40) and held.pop("goal") == ("0038", 33)
    assert set(held.values()) == {("0038", 0)} and len(held) == 9
    held = ask(at_0037, "SELECT * FROM fitness_writer")
    down(at_0037)  # somebody is in it, and may have written since: every kind stays where it is, its old table locked
    assert ask(at_0037, "SELECT * FROM fitness_writer") == held
    assert {name for (name,) in ask(at_0037, "SELECT tbl_name FROM sqlite_master WHERE type = 'trigger'")} == {
        *GONE} - {"entry_version"}
    up(at_0037)
    run(at_0037, "DELETE FROM user", "UPDATE fitness_writer SET last_id = 5 WHERE kind = 'climb'")
    down(at_0037)  # nobody is: a counter 0038 made goes, unless it has given a number
    assert dict(ask(at_0037, "SELECT kind, last_id FROM fitness_writer")) == {"bodyweight": 40, "goal": 33, "climb": 5}


# ---------------------------------------------------------------- down, and up again

def test_down_makes_them_again_empty_and_locked_and_up_goes_again(moved):
    before = shape(moved)
    up(moved)
    after = whole(moved)
    down(moved)
    assert shape(moved) == before
    assert not any(ask(moved, f"SELECT 1 FROM {name}") for name in GONE)
    for table in set(OLD) - {"entry_version"}:
        with pytest.raises(sqlite3.IntegrityError, match="retired"):
            run(moved, "PRAGMA foreign_keys=OFF", OLD[table].format(n=1, lift=1, run=2))
    up(moved)
    assert whole(moved) == after


# ---------------------------------------------------------------- the site after it

def test_the_models_know_none_of_them_and_every_table_there_is(tmp_path):
    url = f"sqlite:///{(tmp_path / 'head.db').as_posix()}"
    new_database(url)
    assert not set(GONE) & set(Base.metadata.tables)
    assert tables(url) == set(Base.metadata.tables) | {"alembic_version"}


def _logs_everything(uid: int) -> dict[str, int]:
    """{kind: the number of the entry this person logs of it}."""
    def ok(answer):
        assert "error" not in answer and "errors" not in answer, answer
        return answer

    by = {"date": "2026-12-15"}
    return {
        "bodyweight": ok(services.log_bodyweight(uid, {"kg": 81, "mode": "reading", **by}, "web"))["id"],
        "measurement": ok(services.log_measurement(uid, {"kind": "waist", "value": 85, **by}, "web"))["id"],
        "lift_session": ok(services.log_lifts(uid, {"sets": [{"exercise": "Deadlift", "weight_kg": 100, "reps": 5}], **by},
                                              "web"))["id"],
        "cardio_entry": ok(services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 30, **by}, "web"))["id"],
        "saved_food": ok(services.save_food(uid, {"name": "Dosa", "serving_label": "1", "kcal_per_serving": 120}, "web"))["id"],
        "food_entry": ok(services.log_food(uid, {"entries": [{"description": "Dal", "kcal": 200}], **by}, "web"))["ids"][0],
        "routine": ok(services.save_routine(uid, {"name": "Pull", "lifts": [{"exercise": "Deadlift", "sets": 3, "reps": 5}]},
                                            "web"))["id"]}


@pytest.fixture
def after(moved, use):
    """The moved database at the head, in use, and two people who then logged one of everything."""
    up(moved, "head")
    use(moved)
    made = {}
    for uid in (1, 2):
        assert "error" not in consent.agree(uid, consent.BOXES)
        made[uid] = _logs_everything(uid)
    return made


def rows(uid: int) -> dict[str, list]:
    with db.new_session() as s:
        held = {name: Base.metadata.tables[name] for name in user_tables()}
        return {name: sorted(map(repr, s.execute(select(t).where(t.c.user_id == uid)).all())) for name, t in held.items()}


def test_what_moved_is_read_and_a_new_entry_has_a_number_never_given_before(after):
    assert set(after[1].values()) == {FLOOR + 1} and set(after[2].values()) == {FLOOR + 2}
    read = services.get_log(1, date=DAY, any_date=True)
    assert (read["totals"]["weigh_ins"], read["totals"]["sessions"]) == (1, 1)
    assert "Dal" in services.export_data(1)["files"]["food_entries.csv"]


@pytest.mark.parametrize("leave", [account.delete_account, account.purge])
def test_an_account_deleted_or_erased_after_it_leaves_no_row_and_the_next_person_keeps_theirs(after, leave):
    """In the tables there are now; before, tests/test_account_every_table.py asked it of the old ones with them."""
    theirs, stays = rows(2), {"call_log", "consent_event", "question_choice", "memory_choice", "fitness_receipt"}
    counts = dict(web._delete_counts(1))
    assert (counts["Weigh-ins"], counts["Lift sessions"], counts["Climbs"], counts["Goals"]) == (2, 2, 1, 1)
    assert "error" not in leave(1)
    left = {name for name, found in rows(1).items() if found}
    assert left <= (set() if leave is account.delete_account else stays) and rows(2) == theirs


def test_an_export_from_before_the_move_still_comes_in(make_user):
    """Its rows as the import page sends them, from the files kept in tests/fixtures/imports/spotter."""
    import csv
    folder = Path(__file__).parent / "fixtures" / "imports" / "spotter"
    with (folder / "bodyweight.csv").open(encoding="utf-8-sig", newline="") as f:
        sent = [{"kind": "bodyweight", "date": row["date"], "weight": float(row["kg"])} for row in csv.DictReader(f)
                if not row["deleted_at"]]
    uid = make_user().id
    done = brought_in(uid, {"rows": sent, "weight_unit": "kg"})
    assert sent and done["row_outcomes"]["written"] == len(sent), done
    again = brought_in(uid, {"rows": sent, "weight_unit": "kg"})
    assert again["row_outcomes"]["written"] == 0


# ---------------------------------------------------------------- the settings a server still has

LEFT_ON_THE_SERVER = {"SPOTTER_REBUILD": "1", **{f"SPOTTER_{area}_WRITER": "stores-1" for area in (
    "WEIGHT", "MEASURE", "ACTIVITY", "FOOD", "PLAN", "MEMORY")}}
SITE = {"AUTHKIT_DOMAIN": "example.authkit.app", "MCP_RESOURCE_URL": "https://spotter.example.app/mcp", "IMPORT_RUNNER": "0"}


@pytest.mark.parametrize("left", [LEFT_ON_THE_SERVER, {}, {"SPOTTER_FOOD_WRITER": "another"}, {"SPOTTER_REBUILD": "no"}],
                         ids=["all seven", "none", "one alone", "the flag, wrong"])
def test_a_writer_s_setting_left_on_the_server_is_ignored(moved, use, provider, logs, left):
    up(moved, "head")
    use(moved)
    db.dispose()
    environ = {**SITE, "DATABASE_URL": moved, **left}
    chosen = config.load_settings(environ)
    assert chosen == config.load_settings({**SITE, "DATABASE_URL": moved})
    with TestClient(create_app(chosen, fetch=provider.fetch)) as client:
        assert (client.get("/health").text, client.get("/ready").text) == ("OK", "OK")
    assert "stores-1" not in logs.text and "SPOTTER_" not in logs.text


# ---------------------------------------------------------------- a form from before the deploy

TOKEN = re.compile(r'name="csrf_token" value="([^"]+)"')


def test_a_page_open_since_before_the_deploy_is_still_sent(web_client, seam):
    """The build before this one ended a form's token with a mark of the writer: the session holds the same one."""
    client = web_client()
    sign_in(client)
    marked = "a-random-part.0123456789abcdef"
    plant_session(client, {**session_of(client), "csrf": marked})
    assert TOKEN.search(client.get("/settings").text)[1] == marked
    r = client.post("/settings/targets", data={"csrf_token": marked, "calorie_target_kcal": "2300"})
    assert r.status_code == 303
    with db.new_session() as s:
        assert s.get(User, only_user().id).calorie_target_kcal == 2300


def test_every_form_the_app_takes_refuses_another_session_s_token_and_signs_nobody_out(web_client, seam):
    client = web_client(operator_name="Asha Example", operator_city="Testpur", operator_state="Teststate",
                        contact_email="help@example.com")
    sign_in(client)
    session, uid = session_of(client), only_user().id
    fill = {"date": "2026-12-01", "kind": "bodyweight"}
    paths = {re.sub(r"\{(\w+)\}", lambda m: fill.get(m[1], "1"), r.path) for r in client.app.routes
             if "POST" in (getattr(r, "methods", None) or ())}
    assert len(paths) >= 35 and {"/consent", "/settings/import", "/sign-out", "/settings/delete"} <= paths
    before = rows(uid)
    for path in sorted(paths):
        r = client.post(path, data={"csrf_token": "another", "key": "an-old-form-key-01"})
        assert r.status_code == 403 and "nothing was changed" in r.text, path
        assert session_of(client)[web.USER] == uid == session[web.USER], path
    assert rows(uid) == before
