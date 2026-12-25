"""Stage 11, B2: /ready and the start say what is wrong with the stores and the database role's rights.

Each database is a copy of one made by the migrations.
/ready is asked of an app whose start did not run, so a state the start refuses can be asked about too. PostgreSQL's
answers come from a stand-in connection: what is sent to a real server, and what it says, is the rig's to show.
Synthetic data; no network."""

import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import anyio
import pytest
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError, ProgrammingError
from starlette.testclient import TestClient

from app import config, db, main, weight_store
from app.config import DEFAULT_DATABASE_URL, ROOT
from app.main import create_app
from app.models import Base
from tests.conftest import new_database, settings

HEAD = weight_store.REVISION


# ---------------------------------------------------------------- the databases and the apps

@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """The file of a database at the head."""
    file = tmp_path_factory.mktemp("ready") / "made.db"
    new_database(address(file))
    return file


@pytest.fixture(autouse=True)
def _as_before(monkeypatch):
    """The code's head read afresh, and the settings and the engine of the run put back."""
    monkeypatch.setattr(main, "_head", [])
    previous = config.get_settings()
    yield
    db.dispose()
    config.use_settings(previous)


@pytest.fixture
def clock(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(main, "ready_clock", lambda: now[0])
    return now


@pytest.fixture
def app_on(made, tmp_path, provider):
    """An app on its own copy of the database, not started."""
    def build(**chosen):
        path = tmp_path / "own.db"
        shutil.copyfile(made, path)
        return create_app(settings(database_url=address(path), **chosen), fetch=provider.fetch)
    return build


def address(path) -> str:
    return f"sqlite:///{Path(path).as_posix()}"


def ready(app) -> tuple[int, str]:
    r = TestClient(app).get("/ready")  # not entered, so the start does not run
    return r.status_code, r.text


def start(app) -> None:
    with TestClient(app):
        pass


def said(logs, start_of_line) -> list[str]:
    return [r.getMessage() for r in logs.records if r.name == "spotter" and r.getMessage().startswith(start_of_line)]


def at_revision(revision) -> None:
    with db.get_engine().begin() as c:
        c.exec_driver_sql("UPDATE alembic_version SET version_num = ?", (revision,))


def test_a_database_at_the_head_is_ready_and_starts(app_on, logs):
    app = app_on()
    assert ready(app) == (200, "OK") and said(logs, "Not ") == []
    start(app)


# ---------------------------------------------------------------- the counters

@pytest.mark.parametrize("kind", weight_store.TABLES)
def test_a_kind_with_no_counter_is_a_no_to_ready_to_the_start_and_to_every_session(app_on, logs, kind):
    app = app_on()
    with db.get_engine().begin() as c:
        c.execute(weight_store.writer.delete().where(weight_store.writer.c.kind == kind))
    assert ready(app) == (503, "Not ready: stores")  # the word and nothing more
    assert said(logs, "Not ready") == [f"Not ready: stores. The database has no counter for {kind}."]
    with pytest.raises(weight_store.WrongWriter, match=kind):
        start(app)
    assert said(logs, "Not starting") == [f"Not starting: The database has no counter for {kind}."]
    with pytest.raises(weight_store.WrongWriter, match=kind):
        with db.session_scope() as s:
            s.connection()


def test_a_store_this_code_does_not_know_is_a_no_to_ready_and_to_the_start(app_on, logs):
    """A later version added one more store, and this code came back."""
    app = app_on()
    with db.get_engine().begin() as c:
        c.execute(weight_store.writer.insert().values(kind="sleep", generation=1, writer="stores-1", last_id=0))
    assert ready(app) == (503, "Not ready: stores")
    assert said(logs, "Not ready") == ["Not ready: stores. The database counts a kind this code does not know: sleep."]
    with pytest.raises(weight_store.WrongWriter, match="sleep"):
        start(app)


# ---------------------------------------------------------------- the start

def test_a_start_at_an_older_revision_names_both(app_on, logs):
    app = app_on()
    at_revision("0034")
    with pytest.raises(weight_store.WrongWriter):
        start(app)
    assert said(logs, "Not starting") == [
        f"Not starting: The database has to be at revision {HEAD}. It is at 0034."]


# ---------------------------------------------------------------- the order

@pytest.mark.parametrize("revision", ["0022", "0034", "0037"])
def test_an_older_revision_is_said_before_a_counter_that_is_not_there(app_on, revision):
    app = app_on()
    with db.get_engine().begin() as c:
        c.execute(weight_store.writer.delete())
    at_revision(revision)
    assert ready(app) == (503, "Not ready: migration")


def test_a_migration_the_stores_do_not_name_is_a_migration_s_fault(app_on, monkeypatch):
    """The code's head moved on and weight_store.REVISION did not: the site cannot start."""
    monkeypatch.setattr(main, "_head", ["0099"])
    app = app_on()
    at_revision("0099")
    assert ready(app) == (503, "Not ready: migration")


# ---------------------------------------------------------------- the log

def test_a_state_that_stays_is_one_line_and_one_that_comes_back_is_another(app_on, logs, clock):
    app = app_on()

    def again():
        clock[0] += main.READY_HOLD_SECONDS
        return ready(app)[1]

    def generation(number):
        with db.get_engine().begin() as c:
            c.exec_driver_sql("UPDATE fitness_writer SET generation = ? WHERE kind = 'note'", (number,))

    generation(2)
    assert [again() for _ in range(3)] == ["Not ready: stores"] * 3
    assert said(logs, "Not ready") == ["Not ready: stores. The database has no counter for note."]
    generation(1)
    assert again() == "OK"
    generation(2)
    assert again() == "Not ready: stores" and len(said(logs, "Not ready")) == 2


# ---------------------------------------------------------------- the rights, on PostgreSQL

EVERY = tuple(weight_store.TABLES)


class Server:
    """Stands in for the engine and its one connection to a PostgreSQL database at the head. lacks: {(what, name,
    column, right)} the role does not have. refuses: the error the read of fitness_writer ends in."""

    def __init__(self, counted=EVERY, lacks=(), refuses=None):
        self.dialect, self.sent, self.asked, self.opened = postgresql.dialect(), [], [], 0
        self.counted, self.lacks, self.refuses, self.broken = counted, set(lacks), refuses, False

    def connect(self):
        self.opened += 1
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def rollback(self):
        self.broken = False

    def scalar(self, statement):
        return HEAD

    def scalars(self, statement):  # fitness_writer
        assert not self.broken, "a statement in a transaction PostgreSQL has already ended"
        self.sent.append(str(statement))
        if self.refuses is not None:
            self.broken = True
            raise self.refuses
        return self.counted

    def execute(self, statement, parameters=None):
        assert not self.broken, "a statement in a transaction PostgreSQL has already ended"
        self.sent.append(str(statement))
        self.asked = list(zip(*(parameters[part] for part in ("whats", "names", "sources", "rights"))))
        rows = [SimpleNamespace(what=what, name=name or "this one", source=column, needed=right, there=True,
                                held=(what, name, column, right) not in self.lacks)
                for what, name, column, right in self.asked]
        return SimpleNamespace(all=lambda: rows)


@pytest.fixture
def asks(monkeypatch, provider):
    """What /ready says of a stand-in server."""
    def ask(server):
        create_app(settings(), fetch=provider.fetch)  # makes these the process's settings
        monkeypatch.setattr(db, "get_engine", lambda: server)
        monkeypatch.setattr(main, "_heads", lambda connection: (HEAD,))
        return anyio.run(main.ReadyCheck().answer)
    yield ask
    monkeypatch.undo()


def test_a_role_with_every_right_is_ready_and_is_asked_once_on_the_one_connection(asks, logs):
    server = Server()
    assert asks(server) is None and said(logs, "Not ready") == []
    assert server.opened == 1 and len(server.sent) == 2  # fitness_writer, then the rights
    assert server.asked == weight_store.wanted_rights()
    assert not any("relowner" in statement or "pg_has_role" in statement for statement in server.sent)


def test_a_role_that_lacks_rights_is_said_and_the_log_names_them(asks, logs):
    server = Server(lacks={("sequence", "fitness_id_goal", None, "USAGE"),
                           ("sequence", "fitness_id_note", None, "USAGE"),
                           ("table", "food_log", None, "INSERT"), ("table", "food_log", None, "UPDATE")})
    assert asks(server) == "rights"
    assert said(logs, "Not ready") == ["Not ready: rights. missing INSERT, UPDATE on table food_log; "
                                       "missing USAGE on sequence fitness_id_goal, fitness_id_note."]


def test_a_missing_counter_is_said_before_a_missing_right(asks):
    server = Server(EVERY[1:], lacks={("table", "food_log", None, "INSERT")})
    assert asks(server) == "stores" and len(server.sent) == 1


def refused(sqlstate):
    error = Exception("permission denied for password=hunter2 at db.internal")
    error.sqlstate = sqlstate
    return error


def test_a_read_postgresql_refuses_for_want_of_a_right_is_a_right_missing(asks, logs):
    server = Server(refuses=ProgrammingError("SELECT", {}, refused("42501")),
                    lacks={("table", "fitness_writer", None, "SELECT")})
    assert asks(server) == "rights"
    assert said(logs, "Not ready") == ["Not ready: rights. missing SELECT on table fitness_writer."]
    assert "hunter2" not in logs.text and "db.internal" not in logs.text


def heads_are(monkeypatch, *heads):
    monkeypatch.setattr(main.MigrationContext, "configure",
                        lambda connection: SimpleNamespace(get_current_heads=lambda: heads))


def test_a_schema_this_role_may_not_use_is_a_right_missing_and_not_an_empty_database(monkeypatch):
    """To such a role the version table is not there at all: no error, and no revision."""
    shut = []
    monkeypatch.setattr(weight_store, "shut_schema", lambda connection: shut.append(connection) or "public")
    heads_are(monkeypatch)
    with pytest.raises(main.LacksRights, match="missing USAGE on schema public"):
        main._heads("this connection")
    assert shut == ["this connection"]
    heads_are(monkeypatch, HEAD)
    assert main._heads("this connection") == (HEAD,) and len(shut) == 1  # not asked where the revision is read
    monkeypatch.setattr(weight_store, "shut_schema", lambda connection: None)
    heads_are(monkeypatch)
    assert main._heads("this connection") == ()


def unreadable(error):
    def heads(connection):
        raise error
    return heads


@pytest.mark.parametrize("error, missing", [
    (main.LacksRights("missing USAGE on schema public."), "rights"),
    (ProgrammingError("SELECT", {}, refused("42501")), "rights"),
    (ProgrammingError("SELECT", {}, refused("42P01")), "database"),
    (OperationalError("SELECT", {}, refused("57014")), "database")], ids=["shut", "no right", "no table", "cut off"])
def test_the_start_goes_on_when_the_database_cannot_be_asked_and_ready_says_what_is_missing(app_on, monkeypatch, error,
                                                                                            missing):
    """A start that refused could not answer /ready, which is what says it."""
    app = app_on()
    monkeypatch.setattr(main, "_heads", unreadable(error))
    with TestClient(app) as client:
        assert (client.get("/ready").status_code, client.get("/ready").text) == (503, f"Not ready: {missing}")


def test_any_other_fault_of_the_database_is_the_database(asks, logs):
    assert asks(Server(refuses=OperationalError("SELECT", {}, refused("57014")))) == "database"
    assert "hunter2" not in logs.text and said(logs, "Not ready") == []


def test_the_rights_asked_for_come_from_the_tables_the_code_names():
    asked = {}
    for what, name, column, right in weight_store.wanted_rights():
        asked.setdefault((what, name, column), set()).add(right)
    every = {"SELECT", "INSERT", "UPDATE", "DELETE"}
    for table in Base.metadata.sorted_tables:
        assert asked[("table", table.name, None)] == ({"SELECT"} if table.name == "fitness_writer" else every), table.name
    assert asked[("table", "import_batch", None)] == every  # import_store is loaded
    assert asked[("table", "alembic_version", None)] == {"SELECT"}
    assert asked[("database", "", None)] == {"CONNECT"} and asked[("schema", "", None)] == {"USAGE"}
    for kind in weight_store.TABLES:
        assert asked[("sequence", f"fitness_id_{kind}", None)] == {"USAGE"}
    owned = {name for what, name, column in asked if what == "sequence" and column}
    assert {"user", "call_log", "activity_set", "fitness_revision"} <= owned and "weight_reading" not in owned


def test_the_rights_are_asked_of_every_table_the_migrations_make(made):
    """In a process that has loaded nothing else, as a shell would."""
    code = ("from app import weight_store; "
            "print(*{row[1] for row in weight_store.wanted_rights() if row[0] == 'table'})")
    asked = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    engine = db.make_engine(address(made))
    try:
        assert set(asked.stdout.split()) == set(inspect(engine).get_table_names()), asked.stderr[-2000:]
    finally:
        engine.dispose()


# ---------------------------------------------------------------- a start with no database to ask

def started(app):
    """(/health, /ready) of an app that has started."""
    with TestClient(app) as client:
        found = [client.get(path) for path in ("/health", "/ready")]
    return [(r.status_code, r.text) for r in found]


NO_DATABASE = [(200, "OK"), (503, "Not ready: database")]


def test_a_start_with_no_database_set_says_the_setting_once_and_answers(provider, logs):
    assert started(create_app(settings(database_url=DEFAULT_DATABASE_URL), fetch=provider.fetch)) == NO_DATABASE
    [line] = said(logs, "Started, and")
    assert "DATABASE_URL" in line and "retry" not in logs.text


def test_a_start_on_a_sqlite_file_that_is_not_there_answers_and_makes_none(tmp_path, provider, logs):
    absent = tmp_path / "absent.db"
    app = create_app(settings(database_url=address(absent), import_runner=True), fetch=provider.fetch)
    assert started(app) == NO_DATABASE and not absent.exists()
    [line] = said(logs, "Started, and")
    assert "DATABASE_URL" in line and absent.name not in logs.text and app.state.import_runner is None
    main._sweep_if_there()
    assert not absent.exists()


def test_a_database_that_is_there_with_nothing_in_it_is_still_refused(tmp_path, provider):
    empty = tmp_path / "empty.db"
    empty.touch()
    with pytest.raises(weight_store.WrongWriter):
        started(create_app(settings(database_url=address(empty)), fetch=provider.fetch))


def test_a_store_that_does_not_fit_takes_no_write_once_the_database_answers_again(made, app_on, monkeypatch, logs):
    """The start could not ask, so it went on. The first read or write of a connection asks again."""
    real = main._heads
    app = app_on()
    with db.get_engine().begin() as c:
        c.execute(weight_store.writer.delete().where(weight_store.writer.c.kind == "note"))
    db.dispose()
    monkeypatch.setattr(main, "_heads", unreadable(OperationalError("SELECT", {}, refused("57014"))))
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        monkeypatch.setattr(main, "_heads", real)
        with pytest.raises(weight_store.WrongWriter):
            with db.session_scope() as s:
                s.execute(weight_store.writer.update().values(last_id=9))
    assert len(said(logs, "Started, and")) == 1 and "hunter2" not in logs.text
