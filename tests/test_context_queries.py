import pytest

from app import db, services
from app.services import consent
from app.services import context_queries as batch

from . import test_data as fixtures


@pytest.fixture
def person(make_user, monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: fixtures.NOW)
    return make_user(time_zone="UTC").id


def test_batch_parity_preserves_source_numbers_and_account_scope(person, make_user):
    other = make_user().id
    fixtures.eat(person, fixtures.TODAY, "Mine", 127)
    fixtures.eat(other, fixtures.TODAY, "Not mine", 555)
    fixtures.weigh(person, fixtures.TODAY, 72)
    queries = [
        {"area": "food", "fields": ["description", "kcal"]},
        {"area": "food", "group_by": ["day"], "totals": {"kcal": ["sum"]}},
        {"area": "weigh_ins"},
    ]
    actual = batch.get_data_batch(person, queries)["results"]
    expected = [{"result": services.get_data(person, query)} for query in queries]
    assert actual == expected
    assert actual[0]["result"]["rows"] == [["Mine", 127]]
    assert actual[2]["result"]["rows"]


def test_invalid_queries_are_bounded_and_never_free_form(person):
    assert batch.get_data_batch(person, [{}] * 6)["error"] == "invalid_batch"
    assert batch.get_data_batch(person, [{"area": "food", "filters": {"meal": "x" * 13_000}}])["error"] == "invalid_batch"
    got = batch.get_data_batch(person, [
        {"area": "food", "sql": "not permitted"},
        {"area": "food", "from_date": fixtures.ago(366).isoformat(), "to_date": fixtures.TODAY.isoformat()},
        {"area": "food", "group_by": ["day"], "totals": {"kcal": ["made_up"]}},
        {"area": "food"},
    ])["results"]
    assert [x.get("error") for x in got] == ["invalid_query", "batch_range_too_long", "invalid_field", None]


def test_joint_row_budget_preserves_cursor(person, monkeypatch):
    monkeypatch.setattr(batch, "MAX_ROWS", 5)
    for i in range(7):
        fixtures.eat(person, fixtures.ago(i), f"Meal {i}", 100)
    query = {"area": "food", "fields": ["description"], "limit": 100}
    a, b = [x["result"] for x in batch.get_data_batch(person, [query, query])["results"]]
    assert len(a["rows"]) == 2 and len(b["rows"]) == 3
    continued = services.get_data(person, {**query, "cursor": a["more"]})
    assert not {row[0] for row in a["rows"]} & {row[0] for row in continued["rows"]}
    assert len(continued["rows"]) == 5


def test_combined_size_cap_is_enforced(person, monkeypatch):
    fixtures.eat(person, fixtures.TODAY, "Meal", 127)
    query = {"area": "food"}
    first = batch.get_data_batch(person, [query])
    monkeypatch.setattr(batch, "MAX_BYTES", batch._size(first))
    assert batch.get_data_batch(person, [query]) == first
    assert batch.get_data_batch(person, [query, query])["error"] == "batch_too_large"


def test_shared_account_is_rechecked_after_snapshot(person, monkeypatch):
    fixtures.eat(person, fixtures.TODAY, "Private", 500)
    original = batch._may_share
    calls = 0

    def revoked(session, user_id):
        nonlocal calls
        calls += 1
        if calls == 2:
            consent.take_back(user_id, "assistant")
        return original(session, user_id)

    monkeypatch.setattr(batch, "_may_share", revoked)
    assert batch.get_data_batch(person, [{"area": "food"}])["error"] == "sharing_not_allowed"
    assert calls == 2


def test_two_reads_share_one_snapshot_when_another_session_writes(person, monkeypatch):
    fixtures.eat(person, fixtures.TODAY, "Already visible", 100)
    with db.get_engine().connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
    original = batch.data._answer
    inserted = False

    def write_after_first_read(*args):
        nonlocal inserted
        result = original(*args)
        if not inserted:
            inserted = True
            fixtures.eat(person, fixtures.TODAY, "Written between queries", 100)
        return result

    query = {"area": "food", "fields": ["description"]}
    monkeypatch.setattr(batch.data, "_answer", write_after_first_read)
    try:
        results = batch.get_data_batch(person, [query, query])["results"]
        assert results[0]["result"]["rows"] == results[1]["result"]["rows"] == [["Already visible"]]
        assert len(services.get_data(person, query)["rows"]) == 2
    finally:
        db.dispose()
        with db.get_engine().connect() as connection:
            connection.exec_driver_sql("PRAGMA journal_mode=DELETE")
