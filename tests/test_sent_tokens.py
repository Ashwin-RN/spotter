"""A yes or a no names the question it answers by a token. What someone sends in its place and cannot be one is an answered or
unknown question like any other, and is never looked up: a database refuses some text outright, such as a NUL, which SQLite
takes and PostgreSQL does not. So what reaches the database is watched here, not only the answer. No network."""
import pytest
from sqlalchemy import event

from app import db, services
from app.services import common, imports, weight
from tests.test_rebirth_memory import person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

NO_TOKEN = ["a\x00b", "\x00" * 32, "a" * 31 + "\x00", "é" * 32, "a" * 5000, "", " ", None, 7, ["a" * 32], {"a": 1}]
DOORS = {
    "a weigh-in's yes": lambda uid, token: weight.resolve(uid, token, "confirm", "web"),
    "a weigh-in's no": lambda uid, token: weight.resolve(uid, token, "cancel", "web"),
    "a set's yes": lambda uid, token: weight.resolve(uid, token, "confirm", "web", kind="lifts"),
    "a set's no": lambda uid, token: weight.resolve(uid, token, "cancel", "web", kind="lifts"),
    "an import's no": lambda uid, token: imports.cancel(uid, token, "web"),
    "an import's yes": lambda uid, token: services.import_entries(
        uid, {"rows": [{"kind": "bodyweight", "date": "2026-12-16", "weight": 80}], "weight_unit": "kg", "dry_run": False,
              "token": token}, "web"),
    "an import's yes, with an exercise of their own": lambda uid, token: services.import_entries(
        uid, {"rows": [{"kind": "lift_set", "date": "2026-12-16", "exercise": "own:1", "weight": 80, "reps": 5}],
              "weight_unit": "kg", "dry_run": False, "token": token, "own": ["Zercher Hold"]}, "web"),
}


@pytest.fixture
def sent(site):
    """The values every statement carries to the database while a test runs, and the person."""
    seen = []

    def watch(conn, cursor, statement, parameters, context, executemany):
        for row in parameters if executemany else [parameters]:
            seen.extend(row.values() if isinstance(row, dict) else row)
    event.listen(db.get_engine(), "before_cursor_execute", watch)
    yield site[2], seen
    event.remove(db.get_engine(), "before_cursor_execute", watch)


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("token", NO_TOKEN, ids=[ascii(t)[:12] for t in NO_TOKEN])
def test_what_cannot_be_a_token_is_refused_and_never_looked_up(sent, door, token):
    uid, seen = sent
    answer = DOORS[door](uid, token)
    assert "error" in answer, answer
    if isinstance(token, str) and token.strip():
        assert token not in seen


def test_a_token_spotter_makes_has_the_shape_of_one():
    from secrets import token_urlsafe
    assert all(common.is_key(token_urlsafe(24)) for _ in range(200))
