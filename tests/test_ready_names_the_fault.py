"""What /ready and the start write in the log when a check fails: the type of the error, and never its words. Synthetic
data only; no network."""

from sqlalchemy.exc import OperationalError
from starlette.testclient import TestClient

from app import main
from tests.test_ready_says_what import ALL, _as_before, app_on, clock, made, ready  # noqa: F401 - fixtures


def secret(kind=RuntimeError):
    def broken(*_, **__):
        raise kind("password=hunter2 at db.internal")
    return broken


def test_ready_names_the_type_of_what_failed_once_and_never_its_words(app_on, logs, clock, monkeypatch):
    app = app_on("unmoved")
    monkeypatch.setattr(main, "_heads", secret(TimeoutError))
    for _ in range(3):
        assert ready(app) == (503, "Not ready: database")
        clock[0] += main.READY_HOLD_SECONDS
    said = [r.getMessage() for r in logs.records if r.name == "spotter" and "ready check" in r.getMessage()]
    assert said == ["The ready check could not read the database: TimeoutError."]
    monkeypatch.setattr(main, "_heads", lambda c: (_ for _ in ()).throw(OperationalError("SELECT", {}, ValueError("x@y"))))
    ready(app)
    assert "could not read the database: OperationalError (ValueError)." in logs.text
    assert "hunter2" not in logs.text and "x@y" not in logs.text


def test_ready_says_when_the_codes_own_migrations_cannot_be_read(app_on, logs, monkeypatch):
    app = app_on("unmoved")
    monkeypatch.setattr(main, "ScriptDirectory", secret(OSError))
    assert ready(app) == (503, "Not ready: migration")
    assert "The ready check could not read the code's migrations: OSError." in logs.text and "hunter2" not in logs.text


def test_a_start_that_could_not_ask_the_database_names_the_type(app_on, logs, monkeypatch):
    app = app_on("moved", **ALL)
    monkeypatch.setattr(main, "_heads", secret(ConnectionError))
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
    said = [r.getMessage() for r in logs.records if r.name == "spotter" and "Started" in r.getMessage()]
    assert said == ["Started, and the stores could not be checked: ConnectionError."]
    assert "hunter2" not in logs.text
