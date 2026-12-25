"""Stage 11, B2: /ready and the start say what is wrong with the new stores' settings and the database role's rights.

Each database is a copy of one made by the migrations and, where it says so, moved by app/move.py or switched in part.
/ready is asked of an app whose start did not run, so a state the start refuses can be asked about too. PostgreSQL's
answers come from a stand-in connection: what is sent to a real server, and what it says, is the rig's to show.
Synthetic data; no network."""

import dataclasses
import shutil
from pathlib import Path
from types import SimpleNamespace

import anyio
import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError, ProgrammingError
from starlette.testclient import TestClient

from app import config, db, main, measure_store, move, weight_store
from app.config import DEFAULT_DATABASE_URL, WRITER_VARIABLES, Settings, load_settings
from app.main import create_app
from tests.conftest import BEFORE_THE_MOVE, new_database, settings

NAME = "stores-1"
ALL = dict(rebuild_enabled=True, **{setting: NAME for setting in WRITER_VARIABLES})
HALF = dict(rebuild_enabled=True, weight_writer=NAME, measure_writer=NAME)
W, M, A, F, P, N = WRITER_VARIABLES.values()
FLAG = "SPOTTER_REBUILD"
HEAD = weight_store.REVISIONS[-1]


# ---------------------------------------------------------------- the databases and the apps

@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """{state: file}: unmoved, moved whole, and half (weight and measurements switched, the rest not)."""
    folder = tmp_path_factory.mktemp("ready")
    files = {state: folder / f"{state}.db" for state in ("unmoved", "moved", "half")}
    new_database(address(files["unmoved"]))
    for state in ("moved", "half"):
        shutil.copyfile(files["unmoved"], files[state])
    engine = db.make_engine(address(files["moved"]))
    assert move.move(engine, writer=NAME)[0] == move.DONE
    engine.dispose()
    engine = db.make_engine(address(files["half"]))
    weight_store.activate(engine, writer=NAME, historical_max=0)
    measure_store.activate(engine, writer=NAME, historical_max=0)
    engine.dispose()
    return files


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
    """An app on its own copy of a state's database, not started."""
    def build(state, **chosen):
        path = tmp_path / f"{state}.db"
        shutil.copyfile(made[state], path)
        return create_app(settings(database_url=address(path), **{**BEFORE_THE_MOVE, **chosen}), fetch=provider.fetch)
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


# ---------------------------------------------------------------- the settings alone

FIT = {
    "nothing": {},
    "the flag alone": {FLAG: "1"},
    "all": {FLAG: "1", **{name: NAME for name in (W, M, A, F, P, N)}},
    "weight alone": {FLAG: "1", W: NAME},
    "some, weight among them": {FLAG: "1", W: NAME, P: NAME},
    "blank writers": {W: " ", N: ""},
}
# What does not fit: (the variables, the ones its words must name)
UNFIT = {
    **{f"{name} without weight's": ({FLAG: "1", name: NAME}, {name, W}) for name in (M, A, F, P, N)},
    "every later one without weight's": ({FLAG: "1", **{name: NAME for name in (M, A, F, P, N)}}, {W, M, A, F, P, N}),
    "weight's without the flag": ({W: NAME}, {FLAG, W}),
    "all without the flag": ({name: NAME for name in (W, M, A, F, P, N)}, {FLAG, W, M, A, F, P, N}),
    "the flag as a word": ({FLAG: "true", W: NAME}, {FLAG, W}),
    "a later one with another name": ({FLAG: "1", W: NAME, M: NAME, F: "stores-2"}, {W, F}),
    "two names, no weight's, no flag": ({F: NAME, P: "stores-2"}, {FLAG, W, F, P}),
}


@pytest.mark.parametrize("variables", FIT.values(), ids=FIT)
def test_settings_that_fit_each_other_are_no_problem(variables):
    assert load_settings(variables).stores_problem is None


@pytest.mark.parametrize("variables, named", UNFIT.values(), ids=UNFIT)
def test_settings_that_do_not_fit_each_other_are_named_and_never_their_values(variables, named):
    problem = load_settings(variables).stores_problem
    assert {name for name in (FLAG, W, M, A, F, P, N) if name in problem} == named
    assert "stores-" not in problem and "true" not in problem


def test_every_area_s_setting_has_its_variable():
    """An area added later is judged with the rest: the stores, the settings and the variables name the same ones."""
    used = list(dict.fromkeys(setting for _, _, setting in weight_store.DOMAINS))
    fields = [f.name for f in dataclasses.fields(Settings) if f.name.endswith("_writer")]
    assert list(WRITER_VARIABLES) == used == fields
    assert WRITER_VARIABLES == {setting: f"SPOTTER_{setting.upper()}" for setting in used}
    assert load_settings({name: f"value of {name}" for name in WRITER_VARIABLES.values()}) == dataclasses.replace(
        load_settings({}), **{setting: f"value of {name}" for setting, name in WRITER_VARIABLES.items()})


@pytest.mark.parametrize("state", ["unmoved", "moved"])
def test_settings_that_do_not_fit_each_other_are_refused_by_every_session_and_by_ready(app_on, state, logs):
    """A later writer without weight's: before, a database that had not moved took it in silence."""
    app = app_on(state, rebuild_enabled=True, food_writer=NAME)
    assert ready(app) == (503, "Not ready: settings")
    assert said(logs, "Not ready") == [
        f"Not ready: settings. {W} must be set when any of these is: {F}."]
    with pytest.raises(weight_store.WrongWriter, match=W):
        with db.session_scope() as s:
            s.connection()


def test_the_settings_are_judged_before_the_database_is_opened(monkeypatch, provider):
    monkeypatch.setattr(main, "_database_heads", lambda: pytest.fail("the database was opened"))
    app = create_app(settings(plan_writer=NAME), fetch=provider.fetch)
    assert ready(app) == (503, "Not ready: settings")


# ---------------------------------------------------------------- the settings against what has switched

OTHER = {**ALL, **{setting: "stores-2" for setting in WRITER_VARIABLES}}
AGAINST = {
    "unmoved, nothing set": ("unmoved", {}, None),
    "unmoved, the flag alone": ("unmoved", dict(rebuild_enabled=True), None),
    "unmoved, all set": ("unmoved", ALL, {W, M, A, F, P, N}),
    "moved, all set": ("moved", ALL, None),
    "moved, nothing set": ("moved", {}, {FLAG, W, M, A, F, P, N}),
    "moved, the flag alone": ("moved", dict(rebuild_enabled=True), {W, M, A, F, P, N}),
    "moved, one left out": ("moved", {**ALL, "memory_writer": None}, {N}),
    "moved, another name": ("moved", OTHER, {W, M, A, F, P, N}),
    "half, the same half": ("half", HALF, None),
    "half, all set": ("half", ALL, {A, F, P, N}),
    "half, weight alone": ("half", dict(rebuild_enabled=True, weight_writer=NAME), {M}),
}


@pytest.mark.parametrize("state, chosen, named", AGAINST.values(), ids=AGAINST)
def test_ready_and_the_start_judge_the_settings_against_what_has_switched(app_on, logs, state, chosen, named):
    app = app_on(state, **chosen)
    if named is None:
        assert ready(app) == (200, "OK") and said(logs, "Not ") == []
        start(app)
        return
    assert ready(app) == (503, "Not ready: settings")  # the word and nothing more
    line, = said(logs, "Not ready")
    assert line.startswith("Not ready: settings. ") and "stores-" not in line and "\n" not in line
    assert {name for name in (FLAG, W, M, A, F, P, N) if name in line} == named
    if chosen.get("weight_writer"):  # with none set the start opens no database, as before
        with pytest.raises(weight_store.WrongWriter):
            start(app)
        assert said(logs, "Not starting") == [line.replace("Not ready: settings. ", "Not starting: ")]


def test_a_store_this_code_does_not_know_is_a_no_to_ready_and_to_the_start(app_on, logs):
    """A later version switched one more store, and this code came back."""
    app = app_on("moved", **ALL)
    with db.get_engine().begin() as c:
        c.execute(weight_store.writer.insert().values(kind="sleep", generation=1, writer=NAME, last_id=0))
    assert ready(app) == (503, "Not ready: settings")
    assert said(logs, "Not ready") == [
        "Not ready: settings. The database has switched a store this code does not know: sleep."]
    with pytest.raises(weight_store.WrongWriter, match="sleep"):
        start(app)


# ---------------------------------------------------------------- the start

def test_a_start_with_settings_that_do_not_fit_refuses_without_opening_a_database(tmp_path, provider, logs):
    nowhere = tmp_path / "none.db"
    app = create_app(settings(database_url=address(nowhere), rebuild_enabled=True, measure_writer=NAME),
                     fetch=provider.fetch)
    with pytest.raises(weight_store.WrongWriter, match=W):
        start(app)
    assert said(logs, "Not starting") == [f"Not starting: {W} must be set when any of these is: {M}."]
    assert not nowhere.exists()


def test_a_start_at_an_older_revision_names_both(app_on, logs):
    app = app_on("moved", **ALL)
    at_revision("0034")
    with pytest.raises(weight_store.WrongWriter):
        start(app)
    assert said(logs, "Not starting") == [
        f"Not starting: The selected storage needs a later revision: {HEAD}. The database is at 0034."]


# ---------------------------------------------------------------- the order

@pytest.mark.parametrize("revision", ["0022", "0034"])
@pytest.mark.parametrize("chosen", [ALL, OTHER, {}], ids=["right", "another name", "none"])
def test_an_older_revision_is_said_before_a_writer_that_does_not_fit(app_on, revision, chosen):
    app = app_on("moved", **chosen)
    at_revision(revision)
    assert ready(app) == (503, "Not ready: migration")


def test_a_migration_the_stores_do_not_name_is_not_called_a_setting(app_on, monkeypatch):
    """The code's head moved on and weight_store.REVISIONS did not: a moved site cannot start, and its settings are
    right. A site that has not moved is as ready as before."""
    monkeypatch.setattr(main, "_head", ["0099"])
    app = app_on("moved", **ALL)
    at_revision("0099")
    assert ready(app) == (503, "Not ready: migration")
    app = app_on("unmoved")
    at_revision("0099")
    assert ready(app) == (200, "OK")


# ---------------------------------------------------------------- the log

def test_a_state_that_stays_is_one_line_and_one_that_comes_back_is_another(app_on, logs, clock):
    app = app_on("moved", **ALL)

    def again():
        clock[0] += main.READY_HOLD_SECONDS
        return ready(app)[1]

    def writer(name):
        with db.get_engine().begin() as c:
            c.exec_driver_sql("UPDATE fitness_writer SET writer = ? WHERE kind = 'note'", (name,))

    writer("stores-2")
    assert [again() for _ in range(3)] == ["Not ready: settings"] * 3
    assert said(logs, "Not ready") == [
        f"Not ready: settings. Not the name the database switched to (note): {N}."]
    writer(NAME)
    assert again() == "OK"
    writer("stores-2")
    assert again() == "Not ready: settings" and len(said(logs, "Not ready")) == 2


# ---------------------------------------------------------------- the rights, on PostgreSQL

class Server:
    """Stands in for the engine and its one connection to a PostgreSQL database at the head. lacks: {(what, name,
    column, right)} the role does not have. refuses: the error the read of fitness_writer ends in."""

    def __init__(self, switched=(), lacks=(), refuses=None):
        self.dialect, self.sent, self.asked, self.opened = postgresql.dialect(), [], [], 0
        self.switched, self.lacks, self.refuses, self.broken = switched, set(lacks), refuses, False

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

    def execute(self, statement, parameters=None):
        assert not self.broken, "a statement in a transaction PostgreSQL has already ended"
        self.sent.append(str(statement))
        if parameters is None:  # fitness_writer
            if self.refuses is not None:
                self.broken = True
                raise self.refuses
            return [SimpleNamespace(kind=kind, generation=1, writer=NAME) for kind in self.switched]
        self.asked = list(zip(*(parameters[part] for part in ("whats", "names", "sources", "rights"))))
        rows = [SimpleNamespace(known=True, what=what, name=name or "this one", source=column, needed=right, there=True,
                                held=(what, name, column, right) not in self.lacks)
                for what, name, column, right in self.asked]
        return SimpleNamespace(all=lambda: rows)


@pytest.fixture
def asks(monkeypatch, provider):
    """What /ready says of a stand-in server."""
    def ask(server, **chosen):
        create_app(settings(**{**BEFORE_THE_MOVE, **chosen}), fetch=provider.fetch)  # makes these the process's settings
        monkeypatch.setattr(db, "get_engine", lambda: server)
        monkeypatch.setattr(main, "_heads", lambda connection: (HEAD,))
        return anyio.run(main.ReadyCheck().answer)
    yield ask
    monkeypatch.undo()


EVERY = tuple(weight_store.TABLES)


def test_a_role_with_every_right_is_ready_and_is_asked_once_on_the_one_connection(asks, logs):
    server = Server(EVERY)
    assert asks(server, **ALL) is None and said(logs, "Not ready") == []
    assert server.opened == 1 and len(server.sent) == 2  # fitness_writer, then the rights
    assert server.asked == move.wanted_rights()
    assert not any("relowner" in statement or "pg_has_role" in statement for statement in server.sent)


def test_a_role_that_lacks_rights_is_said_and_the_log_names_them(asks, logs):
    server = Server(EVERY, lacks={("sequence", "fitness_id_goal", None, "USAGE"),
                                  ("sequence", "fitness_id_note", None, "USAGE"),
                                  ("table", "food_log", None, "INSERT"), ("table", "food_log", None, "UPDATE")})
    assert asks(server, **ALL) == "rights"
    assert said(logs, "Not ready") == ["Not ready: rights. missing INSERT, UPDATE on table food_log; "
                                       "missing USAGE on sequence fitness_id_goal, fitness_id_note."]


def test_nothing_switched_asks_for_no_right(asks):
    server = Server((), lacks={("sequence", "fitness_id_goal", None, "USAGE")})
    assert asks(server) is None and len(server.sent) == 1


def test_a_wrong_setting_is_said_before_a_missing_right(asks):
    server = Server(EVERY, lacks={("table", "food_log", None, "INSERT")})
    assert asks(server, **HALF) == "settings" and len(server.sent) == 1


def test_a_half_switched_database_is_judged_as_it_stands(asks):
    """Its old goal table still takes entries, and nothing takes an id from the new goal sequence yet."""
    half = ("bodyweight", "measurement")
    healthy = {("sequence", "fitness_id_goal", None, "USAGE"), ("table", "bodyweight", None, "INSERT"),
               ("table", "measurement", None, "UPDATE")}
    assert asks(Server(half, lacks=healthy), **HALF) is None
    for lacking in (("table", "goal", None, "INSERT"), ("sequence", "goal", "id", "USAGE"),
                    ("sequence", "fitness_id_bodyweight", None, "USAGE"), ("table", "bodyweight", None, "DELETE")):
        assert asks(Server(half, lacks={lacking}), **HALF) == "rights", lacking


def refused(sqlstate):
    error = Exception("permission denied for password=hunter2 at db.internal")
    error.sqlstate = sqlstate
    return error


def test_a_read_postgresql_refuses_for_want_of_a_right_is_a_right_missing(asks, logs):
    server = Server(EVERY, refuses=ProgrammingError("SELECT", {}, refused("42501")),
                    lacks={("table", "fitness_writer", None, "SELECT")})
    assert asks(server, **ALL) == "rights"
    assert said(logs, "Not ready") == ["Not ready: rights. missing SELECT on table fitness_writer."]
    assert "hunter2" not in logs.text and "db.internal" not in logs.text


def heads_are(monkeypatch, *heads):
    monkeypatch.setattr(main.MigrationContext, "configure",
                        lambda connection: SimpleNamespace(get_current_heads=lambda: heads))


def test_a_schema_this_role_may_not_use_is_a_right_missing_and_not_an_empty_database(monkeypatch):
    """To such a role the version table is not there at all: no error, and no revision."""
    shut = []
    monkeypatch.setattr(move, "shut_schema", lambda connection: shut.append(connection) or "public")
    heads_are(monkeypatch)
    with pytest.raises(main.LacksRights, match="missing USAGE on schema public"):
        main._heads("this connection")
    assert shut == ["this connection"]
    heads_are(monkeypatch, HEAD)
    assert main._heads("this connection") == (HEAD,) and len(shut) == 1  # not asked where the revision is read
    monkeypatch.setattr(move, "shut_schema", lambda connection: None)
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
    app = app_on("moved", **ALL)
    monkeypatch.setattr(main, "_heads", unreadable(error))
    with TestClient(app) as client:
        assert (client.get("/ready").status_code, client.get("/ready").text) == (503, f"Not ready: {missing}")


def test_any_other_fault_of_the_database_is_the_database(asks, logs):
    assert asks(Server(EVERY, refuses=OperationalError("SELECT", {}, refused("57014"))), **ALL) == "database"
    assert "hunter2" not in logs.text and said(logs, "Not ready") == []


def test_the_rights_wanted_of_each_half_are_the_old_path_s_or_the_new_one_s():
    whole = move.wanted_rights()
    assert move.wanted_rights(EVERY) == whole
    for area in move.AREAS:
        asked = set(move.wanted_rights(tuple(area.old)))
        for other in move.AREAS:
            for table in other.retired:
                assert (("table", table, None, "INSERT") in asked) is (other is not area), table
            for kind in other.old:
                assert (("sequence", f"fitness_id_{kind}", None, "USAGE") in asked) is (other is area), kind


# ---------------------------------------------------------------- a start with no database to ask

def started(app):
    """(/health, /ready) of an app that has started."""
    with TestClient(app) as client:
        found = [client.get(path) for path in ("/health", "/ready")]
    return [(r.status_code, r.text) for r in found]


NO_DATABASE = [(200, "OK"), (503, "Not ready: database")]


def test_a_start_with_no_database_set_says_the_setting_once_and_answers(provider, logs):
    assert started(create_app(settings(database_url=DEFAULT_DATABASE_URL, **ALL), fetch=provider.fetch)) == NO_DATABASE
    [line] = said(logs, "Started, and")
    assert "DATABASE_URL" in line and "retry" not in logs.text


def test_a_start_on_a_sqlite_file_that_is_not_there_answers_and_makes_none(tmp_path, provider, logs):
    absent = tmp_path / "absent.db"
    app = create_app(settings(database_url=address(absent), import_runner=True, **ALL), fetch=provider.fetch)
    assert started(app) == NO_DATABASE and not absent.exists()
    [line] = said(logs, "Started, and")
    assert "DATABASE_URL" in line and absent.name not in logs.text and app.state.import_runner is None
    main._sweep_if_there()
    assert not absent.exists()


def test_a_database_that_is_there_with_nothing_in_it_is_still_refused(tmp_path, provider):
    empty = tmp_path / "empty.db"
    empty.touch()
    with pytest.raises(weight_store.WrongWriter):
        started(create_app(settings(database_url=address(empty), **ALL), fetch=provider.fetch))


def test_a_store_that_does_not_fit_takes_no_write_once_the_database_answers_again(made, app_on, monkeypatch, logs):
    """The start could not ask, so it went on. The first read or write of a connection asks again."""
    real = main._heads
    app = app_on("moved", **{**ALL, **{setting: "another-1" for setting in WRITER_VARIABLES}})
    monkeypatch.setattr(main, "_heads", unreadable(OperationalError("SELECT", {}, refused("57014"))))
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        monkeypatch.setattr(main, "_heads", real)
        with pytest.raises(weight_store.WrongWriter):
            with db.session_scope() as s:
                s.execute(weight_store.writer.update().values(writer="x"))
    assert len(said(logs, "Started, and")) == 1 and "hunter2" not in logs.text
