"""Security part 2, package F: policy and records (docs/contracts/security-part-2.md, D32 to D37 and "Policy words").

The food caches swept after usda.CACHE_DAYS in the hourly clean-up, a food an entry names kept, the pick and the delete
with their locks, a food write's share lock and its second fetch, and the clean-up's timer (D32); the four /privacy
lines and the policy date (D33); an import's sets counted after times (D34); the owner's record of a close and of a
note deleted, and migration 0019 (D35); the close command's dry run and code (D36); the cap on open goals (D37).

No outside request: the provider's delete, the code exchange (the web seam replaces it again) and USDA's urlopen (a
test's fake replaces it again) are replaced here. Names only this branch has are read inside the tests, so the file
collects on main too. A test that held before these rules says it is a guard.
"""

import asyncio
import logging
import tempfile
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic import command
from sqlalchemy import event, func, inspect, select, update
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from app import calllog, close_account, config, db, services, users, web, web_auth
from app.db import make_engine
from app.main import create_app
from app.models import Feedback, OwnerAction, UsdaFood, UsdaSearch, User
from app.weight_store import Receipt
from tests.live import FoodEntry, Goal, revision_of
from app.services import common, consent, food, goals, imports, usda

from . import test_import as ti
from .conftest import TEST_DIR, alembic_config, settings, sign
from .test_idempotency import kept_as
from .test_mcp import call
from .test_policy_pages import FILLED, main_of
from .test_usda import KEY, Fake, banana
from .test_web import (  # noqa: F401 - fixtures
    client, only_user, plain_words, plant_session, post, seam, session_of, sign_in, today_of, web_client,
)

WEB_PERSON = "user_01WEB"  # the web seam's subject: the owner where OWNER_USER_ID names it
DAY = timedelta(days=1)


@pytest.fixture(autouse=True)
def no_outside(monkeypatch):
    async def deleted(subject):
        return None

    async def no_exchange(*args, **kwargs):
        raise AssertionError("an exchange reached the provider")

    def no_usda(*args, **kwargs):
        raise AssertionError("a request reached USDA")

    monkeypatch.setattr(web_auth, "delete_identity", deleted)
    monkeypatch.setattr(web_auth, "exchange", no_exchange)
    monkeypatch.setattr(usda, "urlopen", no_usda)


@pytest.fixture
def usda_on():
    config.use_settings(settings(usda_api_key=KEY))


@pytest.fixture
def admitted():
    """The app's Admission in the context, as a route or an MCP call holds it: a fresh one, given back after."""
    admission = common.Admission(10, 1.0)
    held = common.ADMISSION.set(admission)
    yield admission
    common.ADMISSION.reset(held)


@contextmanager
def as_call(user_id: int):
    """The call running for this account, as the MCP door sets it (common.CALL)."""
    held = common.CALL.set(common.Call("log", "claude", user_id, None))
    try:
        yield
    finally:
        common.CALL.reset(held)


def count(model, *where) -> int:
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(model).where(*where))


def _pg(statement) -> str:
    from sqlalchemy.dialects import postgresql

    return " ".join(str(statement.compile(dialect=postgresql.dialect())).split())


@contextmanager
def caught():
    """Every ORM statement a session runs meanwhile, as the PostgreSQL dialect would send it."""
    seen: list[str] = []

    def run(state):
        try:
            seen.append(_pg(state.statement))
        except Exception:  # noqa: BLE001 - a statement built for SQLite alone (the cache's upsert)
            seen.append(" ".join(str(state.statement).split()))

    event.listen(Session, "do_orm_execute", run)
    try:
        yield seen
    finally:
        event.remove(Session, "do_orm_execute", run)


def cached_food(fdc_id: int, fetched_at) -> UsdaFood:
    return UsdaFood(fdc_id=fdc_id, description="Oats", data_type="SR Legacy", kcal_per_100g=389.0,
                    fetched_at=fetched_at, macros_read=True)


def usda_entry(user_id: int, fdc_id: int, hidden: bool = False) -> FoodEntry:
    now = db.utcnow()
    return FoodEntry(user_id=user_id, date=date(2026, 5, 1), meal="lunch", description="Oats", kcal=100,
                     source="usda", estimated=False, usda_fdc_id=fdc_id, grams=100, logged_by="claude",
                     dedupe_key=f"k{fdc_id}", deleted_at=now if hidden else None)


def hourly_sweep(monkeypatch) -> None:
    """The clean-up with only the hourly group due: the daily group swept a moment ago."""
    monkeypatch.setattr(calllog, "_swept", db.utcnow())
    monkeypatch.setattr(calllog, "_swept_keys", None)
    monkeypatch.setattr(calllog, "_retry", None)
    monkeypatch.setattr(calllog, "_retry_keys", None)
    calllog.sweep()


def foods() -> list[int]:
    with db.session_scope() as s:
        return sorted(s.scalars(select(UsdaFood.fdc_id)))


def searches() -> list[str]:
    with db.session_scope() as s:
        return sorted(s.scalars(select(UsdaSearch.query_key)))


# ---------------------------------------------------------------- D32: the food caches in the hourly clean-up

def test_food_searches_and_foods_older_than_cache_days_go_in_the_hourly_clean_up_and_younger_ones_stay(monkeypatch):
    now = db.utcnow()
    old, young = now - timedelta(days=usda.CACHE_DAYS, minutes=1), now - timedelta(days=usda.CACHE_DAYS - 1)
    with db.session_scope() as s:
        s.add_all([UsdaSearch(query_key="old dal", fdc_ids="[1]", fetched_at=old),
                   UsdaSearch(query_key="new dal", fdc_ids="[2]", fetched_at=young),
                   cached_food(1, old), cached_food(2, young)])
    hourly_sweep(monkeypatch)
    assert searches() == ["new dal"] and foods() == [2]
    assert calllog._retry_keys is None and calllog._swept_keys is not None  # the hourly group finished


def test_a_food_an_entry_names_stays_hidden_entries_included_and_one_no_entry_names_goes(monkeypatch, make_user):
    uid = make_user().id
    old = db.utcnow() - timedelta(days=usda.CACHE_DAYS + 5)
    with db.session_scope() as s:
        s.add_all([cached_food(1, old), cached_food(2, old), cached_food(3, old)])
        s.add_all([usda_entry(uid, 2), usda_entry(uid, 3, hidden=True)])
    hourly_sweep(monkeypatch)
    assert foods() == [2, 3]


def test_a_food_another_account_s_entry_names_stays_after_the_first_account_is_deleted(monkeypatch, make_user):
    """Deleting your account: the foods stay while another account's entry uses them."""
    gone, kept = make_user(), make_user()
    old = db.utcnow() - timedelta(days=usda.CACHE_DAYS + 5)
    with db.session_scope() as s:
        s.add_all([cached_food(1, old), cached_food(2, old)])
        s.add_all([usda_entry(gone.id, 1), usda_entry(gone.id, 2), usda_entry(kept.id, 2)])
    assert services.delete_account(gone.id)["deleted"] is True
    hourly_sweep(monkeypatch)
    assert foods() == [2]


def test_the_pick_skips_locked_rows_and_the_delete_checks_the_age_and_the_entries_again_on_each_row():
    with db.session_scope() as s:
        s.add_all([cached_food(4242, db.utcnow() - timedelta(days=usda.CACHE_DAYS + 1)),
                   UsdaSearch(query_key="oats", fdc_ids="[4242]",
                              fetched_at=db.utcnow() - timedelta(days=usda.CACHE_DAYS + 1))])
    with caught() as seen:
        calllog._delete_food_caches(db.utcnow())
    picks = [st for st in seen if st.startswith("SELECT") and "FOR UPDATE SKIP LOCKED" in st]
    assert [p.split(" FROM ")[1].split()[0] for p in picks] == ["usda_search", "usda_food"]
    deletes = [st for st in seen if st.startswith("DELETE FROM usda_")]
    assert [d.split()[2] for d in deletes] == ["usda_search", "usda_food"]
    food_pick, food_delete = picks[1], deletes[1]
    assert "NOT (EXISTS" in food_pick and "usda_food.fetched_at <" in food_pick
    assert "usda_food.fdc_id IN" in food_delete and "usda_food.fetched_at <" in food_delete
    assert "NOT (EXISTS" in food_delete
    assert "SELECT" not in food_delete.split("NOT (EXISTS")[0]  # the picked keys, not a subquery
    assert "usda_search.query_key IN" in deletes[0] and "usda_search.fetched_at <" in deletes[0]
    assert foods() == [] and searches() == []


def test_the_delete_runs_even_when_the_pick_is_empty():
    with caught() as seen:
        assert calllog._delete_food_caches(db.utcnow()) == [True, True]
    assert [st.split()[2] for st in seen if st.startswith("DELETE FROM")] == ["usda_search", "usda_food"]


def test_a_food_named_by_an_entry_after_the_pick_stays(make_user, monkeypatch):
    user = make_user()
    with db.session_scope() as s:
        s.add(cached_food(4242, db.utcnow() - timedelta(days=usda.CACHE_DAYS + 1)))
    real = calllog.sweep_delete

    def named_first(*args, **kwargs):
        with db.session_scope() as s:  # a write names the food between the pick and the delete
            s.add(usda_entry(user.id, 4242))
        return real(*args, **kwargs)

    monkeypatch.setattr(calllog, "sweep_delete", named_first)
    calllog._delete_food_caches(db.utcnow())
    assert foods() == [4242]


def test_a_food_fetched_again_after_the_pick_stays(monkeypatch):
    with db.session_scope() as s:
        s.add(cached_food(4242, db.utcnow() - timedelta(days=usda.CACHE_DAYS + 1)))
    real = calllog.sweep_delete

    def fetched_first(*args, **kwargs):
        with db.session_scope() as s:  # a lookup stores the food again between the pick and the delete
            s.execute(update(UsdaFood).where(UsdaFood.fdc_id == 4242).values(fetched_at=db.utcnow()))
        return real(*args, **kwargs)

    monkeypatch.setattr(calllog, "sweep_delete", fetched_first)
    calllog._delete_food_caches(db.utcnow())
    assert foods() == [4242]


def test_the_other_four_deletes_keep_their_one_statement_a_guard(monkeypatch):
    """Guard: the call log, the entry versions, the feedback and the write keys are each deleted by one statement a
    batch, with no pick and no lock (only the two food caches changed)."""
    monkeypatch.setattr(calllog, "_swept", None)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    with caught() as seen:
        calllog.sweep()
    tables = ("call_log", "entry_version", "feedback", "write_key")
    for table in tables:
        mine = [st for st in seen if st.startswith(f"DELETE FROM {table} ")]
        assert len(mine) == 1 and f"WHERE {table}.id IN (SELECT {table}.id" in mine[0], (table, mine)
    assert not any("FOR UPDATE" in st and any(f"FROM {t} " in st for t in tables) for st in seen)


def test_a_failing_cache_delete_leaves_the_hourly_group_due_again_and_logs_its_type(monkeypatch, caplog):
    real = calllog.sweep_delete

    def broken(key, *args, **kwargs):
        if key.class_ is UsdaFood:
            raise RuntimeError("the foods' delete failed: secret words")
        return real(key, *args, **kwargs)

    monkeypatch.setattr(calllog, "sweep_delete", broken)
    with caplog.at_level(logging.WARNING, logger="spotter.calllog"):
        hourly_sweep(monkeypatch)
    assert "The foods could not be swept: RuntimeError" in caplog.text and "secret words" not in caplog.text
    assert calllog._retry_keys is not None  # due again SWEEP_RETRY_MINUTES on


# ---------------------------------------------------------------- D32: a food write's share lock and second fetch

def gone_under_the_lock(monkeypatch, fdc_id: int, times: int = 1, taken_by=food) -> list:
    """The clean-up deletes this cached food after the write's lookup and before its lock, `times` times: food's own
    lock_user is wrapped. Returns the list of the account ids each lock was asked for. taken_by: where the lock is
    taken, common for a call through the door, whose write holds one lock from its key to its kept answer (weight.atomic)."""
    real, locked = taken_by.lock_user, []

    def lock(s, user_id, **how):
        locked.append(user_id)
        if len(locked) <= times:
            with db.session_scope() as other:
                other.execute(UsdaFood.__table__.delete().where(UsdaFood.fdc_id == fdc_id))
        return real(s, user_id, **how)

    monkeypatch.setattr(taken_by, "lock_user", lock)
    return locked


def test_a_food_write_takes_a_share_lock_on_the_cached_foods_it_uses(make_user, usda_on):
    user = make_user()
    with db.session_scope() as s:
        s.add(cached_food(4242, db.utcnow()))
    with caught() as seen:
        r = services.log_food(user.id, {"entries": [{"usda_fdc_id": 4242, "grams": 100}]}, "claude")
    assert "error" not in r, r
    held = [st for st in seen if st.startswith("SELECT usda_food.fdc_id") and st.endswith("FOR SHARE")]
    assert held and "usda_food.fdc_id IN" in held[0]


@pytest.mark.parametrize("budget", ["process", "account"])
def test_a_food_gone_under_the_lock_is_fetched_again_and_the_second_request_counts_in_both_budgets(
        make_user, usda_on, admitted, monkeypatch, budget):
    """D32 and D9: the write rolls back, fetches the food again outside the lock and lands once. The second request
    to USDA went through both budgets: with each at 2, the two requests fill it."""
    monkeypatch.setattr(usda, "PROCESS_BUDGET" if budget == "process" else "ACCOUNT_BUDGET", 2)
    user = make_user()
    f = Fake(banana(fdc_id=4242, shape="detail"))
    monkeypatch.setattr(usda, "urlopen", f)
    locked = gone_under_the_lock(monkeypatch, 4242)
    with as_call(user.id):
        r = services.log_food(user.id, {"entries": [{"usda_fdc_id": 4242, "grams": 100}]}, "claude")
        assert "error" not in r, r
        assert usda._spent() == budget  # both requests counted: the third is refused by the budget set to 2
    assert len(f.requests) == 2 and locked == [user.id, user.id]
    assert count(FoodEntry) == 1 and foods() == [4242]


def test_the_second_run_goes_on_with_what_its_second_fetch_gave(make_user, usda_on, monkeypatch):
    """The food goes under the lock on both runs: the write runs twice, never a third time, and lands."""
    user = make_user()
    f = Fake(banana(fdc_id=4242, shape="detail"))
    monkeypatch.setattr(usda, "urlopen", f)
    locked = gone_under_the_lock(monkeypatch, 4242, times=2)
    r = services.log_food(user.id, {"entries": [{"usda_fdc_id": 4242, "grams": 100}]}, "claude")
    assert "error" not in r and r["entries"][0]["usda_fdc_id"] == 4242
    assert len(f.requests) == 2 and locked == [user.id, user.id] and count(FoodEntry) == 1


def test_a_saved_meal_whose_food_went_under_the_lock_fetches_it_again(make_user, usda_on, monkeypatch):
    user = make_user()
    f = Fake(banana(fdc_id=4242, shape="detail"))
    monkeypatch.setattr(usda, "urlopen", f)
    locked = gone_under_the_lock(monkeypatch, 4242)
    r = services.save_food(user.id, {"name": "Oat bowl", "items": [{"usda_fdc_id": 4242, "grams": 100},
                                                                {"description": "Milk", "kcal": 60}]}, "claude")
    assert "error" not in r, r
    assert len(f.requests) == 2 and locked == [user.id, user.id] and foods() == [4242]


def test_a_keyed_food_write_whose_food_went_under_the_lock_lands_once_and_keeps_its_key(make_client, monkeypatch):
    """Through the door, with a key: the first run's key row went with its rollback, so the second run claims the key
    again; the answer is kept, and the same send again gets it with no second entry."""
    http = make_client(usda_api_key=KEY)
    token = sign()
    f = Fake(banana(fdc_id=4242, shape="detail"))
    monkeypatch.setattr(usda, "urlopen", f)
    gone_under_the_lock(monkeypatch, 4242, times=2, taken_by=common)  # the look for a kept answer, then the write
    arguments = {"kind": "food", "details": {"entries": [{"usda_fdc_id": 4242, "grams": 100}]}, "key": "food-0001"}
    first = call(http, token, "log", arguments)
    assert first["isError"] is False, first
    with db.session_scope() as s:
        kept = list(s.execute(select(Receipt.key, Receipt.answer)))
    assert len(kept) == 1 and kept[0][0] == kept_as("food-0001") and kept[0][1] is not None
    again = call(http, token, "log", arguments)
    assert again == first and count(FoodEntry) == 1 and len(f.requests) == 2


# ---------------------------------------------------------------- D32: the timer

def test_the_timer_runs_the_clean_up_with_no_traffic_with_the_admission_and_stops_at_shutdown(provider, monkeypatch):
    calls, seen = [], []
    monkeypatch.setattr(calllog, "SWEEP_RETRY_MINUTES", 0.001)  # 0.06 seconds

    def start_sweep():
        try:
            asyncio.get_running_loop()
            calls.append("on the event loop")
        except RuntimeError:  # a worker thread runs no event loop
            calls.append("in a worker thread")
        seen.append(common.ADMISSION.get())

    monkeypatch.setattr(calllog, "start_sweep", start_sweep)
    client = TestClient(create_app(settings(), fetch=provider.fetch))
    with client:
        until = time.monotonic() + 10
        while len(calls) < 2 and time.monotonic() < until:  # no request is sent: the timer alone
            time.sleep(0.01)
        timer = client.app.state.sweep_timer
        admission = client.app.state.admission
    assert len(calls) >= 2 and all(a is admission for a in seen)
    assert set(calls) == {"in a worker thread"}  # never on the event loop, where a sweep would hold every request
    assert timer.done() and timer.cancelled()


def test_the_lifespan_stops_the_timer_before_it_ends_with_the_event_loop_still_running():
    """The lifespan cancels and awaits the timer itself: an event loop that closes cancels what is left anyway, so
    the look is taken while the loop still runs."""
    from app import main

    app = SimpleNamespace(state=SimpleNamespace())

    async def run() -> tuple[bool, bool]:
        async with main.lifespan_for(None, common.Admission(10, 1.0))(app):
            running = not app.state.sweep_timer.done()
        return running, app.state.sweep_timer.cancelled()

    assert asyncio.run(run()) == (True, True)


def test_a_fault_in_the_timer_s_clean_up_is_logged_by_its_type_and_the_timer_goes_on(provider, monkeypatch, caplog):
    calls = []
    monkeypatch.setattr(calllog, "SWEEP_RETRY_MINUTES", 0.001)

    def start_sweep():
        calls.append(1)
        raise RuntimeError("secret words")

    monkeypatch.setattr(calllog, "start_sweep", start_sweep)
    with caplog.at_level(logging.WARNING, logger="spotter"):
        with TestClient(create_app(settings(), fetch=provider.fetch)):
            until = time.monotonic() + 10
            while len(calls) < 3 and time.monotonic() < until:
                time.sleep(0.01)
    assert len(calls) >= 3
    assert "The clean-up timer: RuntimeError" in caplog.text and "secret words" not in caplog.text


# ---------------------------------------------------------------- D33: the four /privacy lines and the date

# The four new lines, typed here from the contract's "Policy words", with the days as {days}.
POLICY_LINES = (
    "The search words and the foods that came back are removed at the first clean-up after {days} days have passed "
    "since Spotter last looked them up at USDA. A food stays while an entry in any account uses it, hidden entries "
    "included.",
    "Food search words and the foods that came back: until the first clean-up after {days} days have passed since "
    "Spotter last looked them up at USDA. A food stays while an entry in any account uses it, hidden entries included.",
    "Clean-up runs by itself while Spotter's server runs. If the server is stopped, or a clean-up fails or does not "
    "finish, a row stays past its limit until a later clean-up removes it.",
    "Food search words and the foods that came back, which never had an account on them, until the first clean-up "
    "after {days} days have passed since Spotter last looked them up at USDA. A food stays while another account's "
    "entry uses it, hidden entries included.",
)
OLD_LINES = ("The search words are kept with no end date.", "Food search words: with no end date.",
             "Clean-up runs only while Spotter is in use.", "Food search words, which never had an account on them.")


@pytest.fixture
def filled(web_client):
    return web_client(**FILLED)


@pytest.mark.parametrize("days", [None, 45])
def test_the_four_privacy_lines_are_the_contract_s_with_the_days_from_cache_days(filled, monkeypatch, days):
    if days is not None:
        monkeypatch.setattr(usda, "CACHE_DAYS", days)
    words = plain_words(main_of(filled.get("/privacy").text))
    for line in POLICY_LINES:
        assert line.format(days=usda.CACHE_DAYS) in words, line
    for line in OLD_LINES:
        assert line not in words, line
    assert "food_search_days" not in web.POLICY_NUMBERS  # passed beside POLICY_NUMBERS, read from usda


def test_the_policy_date_moves_to_8_december_2026_and_no_one_is_asked_again():
    assert consent.POLICY_DATE == date(2026, 12, 25)
    assert consent.ASK_AGAIN_BEFORE == date(2026, 12, 5)


# ---------------------------------------------------------------- D34: sets after times

@pytest.fixture
def import_clock(monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: ti.NOW)


@pytest.mark.parametrize("times", [20, "20", 20.0], ids=["a number", "text", "a float"])
def test_sets_are_counted_after_times_against_the_per_call_cap(make_user, import_clock, times):
    user = make_user(time_zone=ti.ZONE)
    rows = ([ti.lift(ti.ago(n), *[("Deadlift", 100, 5, times)] * 10) for n in range(1, 6)]
            + [ti.lift(ti.ago(6), ("Deadlift", 100, 5))])
    before = ti.everything()
    r = ti.imp(user, *rows)
    assert r["error"] == "items_out_of_range"
    assert r["message"] == "These rows hold 1,001 sets and food entries. The most in one call is 1,000."
    assert ti.everything() == before


def test_exactly_1000_sets_after_times_are_taken_a_guard(make_user, import_clock):
    """Guard: the cap and its number do not change; 50 set items of times 20 are the 1,000 a call holds."""
    user = make_user(time_zone=ti.ZONE)
    rows = [ti.lift(ti.ago(n), *[("Deadlift", 100, 5, 20)] * 10) for n in range(1, 6)]
    r = ti.imp(user, *rows, dry=True)
    assert "error" not in r, r


@pytest.mark.parametrize("times", [10 ** 9, "lots", 0, 2.5])
def test_a_times_the_row_refuses_counts_as_one_and_its_row_says_why_a_guard(make_user, import_clock, times):
    """Guard: a bad times is the row's own refusal, never the whole call's cap."""
    user = make_user(time_zone=ti.ZONE)
    r = ti.imp(user, ti.lift(ti.ago(1), ("Deadlift", 100, 5, times)), dry=True)
    assert r.get("error") != "items_out_of_range" and r["failed"], r


@pytest.mark.parametrize("item, counted", [({"times": 20}, 20), ({"times": "20"}, 20), ({"times": 20.0}, 20),
                                           ({"times": 10 ** 9}, 1), ({"times": "lots"}, 1), ({"times": 0}, 1),
                                           ({"times": 2.5}, 1), ({"times": None}, 1), ({}, 1), ("not a set", 1)])
def test_a_set_item_counts_as_its_times_as_the_row_reads_it_and_a_times_the_row_refuses_as_one(item, counted):
    assert imports._counted(item) == counted


# ---------------------------------------------------------------- D35: the owner's record

def add_note(user_id: int) -> int:
    with db.session_scope() as s:
        note = Feedback(user_id=user_id, text="A note.", dedupe_key=f"{user_id}-{time.monotonic_ns()}",
                        created_at=db.utcnow(), doing="", expected="", happened="")
        s.add(note)
        s.flush()
        return note.id


def record() -> list[tuple]:
    with db.session_scope() as s:
        return [(r.action, r.account_id, r.by_account_id, r.reason)
                for r in s.scalars(select(OwnerAction).order_by(OwnerAction.id))]


def test_the_owner_s_feedback_delete_leaves_one_del_note_row_a_note_in_the_same_transaction(make_user):
    owner, bea, cal = make_user(subject="user_01OWNER"), make_user(), make_user()
    notes = [add_note(bea.id), add_note(bea.id), add_note(cal.id)]
    r = services.owner_delete_feedback({"ids": [*notes, 987654]}, owner.id)
    assert r["deleted"] == sorted(notes) and r["not_found"] == [987654]
    assert sorted(record()) == sorted([("del_note", bea.id, owner.id, None), ("del_note", bea.id, owner.id, None),
                                       ("del_note", cal.id, owner.id, None)])
    assert services.owner_delete_feedback({"ids": notes}, owner.id)["deleted"] == [] and len(record()) == 3


def test_a_feedback_delete_with_no_owner_named_records_nothing_a_guard(make_user):
    """Guard: the service called with no owner (a direct call) records nothing, as before."""
    note = add_note(make_user().id)
    assert services.owner_delete_feedback({"ids": [note]})["deleted"] == [note] and record() == []


def test_a_failed_feedback_delete_leaves_no_record_row(make_user, monkeypatch):
    owner, note = make_user(subject="user_01OWNER"), add_note(make_user().id)

    def commit(self):
        raise RuntimeError("the commit failed")

    with monkeypatch.context() as patched:
        patched.setattr(Session, "commit", commit)
        with pytest.raises(RuntimeError):
            services.owner_delete_feedback({"ids": [note]}, owner.id)
    assert record() == [] and count(Feedback) == 1


@pytest.fixture
def owner_web(web_client):
    client = web_client(owner_user_id=WEB_PERSON)
    sign_in(client)
    return client


def test_the_delete_page_records_the_note_deleted_with_the_owner_s_account(owner_web, make_user):
    bea = make_user(email="bea@example.com")
    note = add_note(bea.id)
    r = post(owner_web, "/owner/feedback/delete", ids=str(note))
    assert r.status_code == 303 and r.headers["location"] == "/owner/feedback?saved=deleted"
    assert record() == [("del_note", bea.id, only_owner().id, None)]
    assert post(owner_web, "/owner/feedback/delete", ids=str(note)).headers["location"].endswith("saved=gone")
    assert len(record()) == 1  # nothing deleted: nothing recorded


def test_a_stale_delete_post_deletes_nothing_and_records_nothing(owner_web, make_user):
    note = add_note(make_user().id)
    s = session_of(owner_web)
    s[web.SIGNED_IN_AT] = int(time.time()) - 3600  # an hour-old sign-in: past the fresh window
    plant_session(owner_web, s)
    r = post(owner_web, "/owner/feedback/delete", ids=str(note))
    assert r.status_code == 303 and "/sign-in?to=" in r.headers["location"]
    assert record() == [] and count(Feedback) == 1


def only_owner() -> User:
    with db.session_scope() as s:
        return s.scalar(select(User).where(User.subject == WEB_PERSON))


def test_the_record_shows_a_close_and_a_note_deleted_in_its_words(owner_web, make_user):
    bea, cal = make_user(email="bea@example.com"), make_user(email="cal@example.com")
    owner = only_owner()
    with db.session_scope() as s:
        s.add(OwnerAction(by_account_id=None, action="close", account_id=bea.id))
        s.add(OwnerAction(by_account_id=owner.id, action="del_note", account_id=cal.id))
    page = owner_web.get("/owner/accounts").text
    section = page[page.index('aria-labelledby="record-title"'):]
    rows = [plain_words(row) for row in section.split("<tbody>")[1].split("</tbody>")[0].split("</tr>") if "<td" in row]
    assert any(f"Closed Account {bea.id} The close command" in row for row in rows), rows
    assert any(f"Note deleted Account {cal.id} Account {owner.id}" in row for row in rows), rows
    assert "The last 2 actions, newest first." in plain_words(section)


def test_a_close_or_a_note_row_does_not_make_the_suspend_form_out_of_date(owner_web, make_user):
    """D29's newest record counts suspend and lift only: a close or a note deleted after the form was drawn is not
    a change of status."""
    bea = make_user(email="bea@example.com")
    page = owner_web.get(f"/owner/accounts?account={bea.id}").text
    drawn = page.split('name="drawn" value="')[1].split('"')[0]
    with db.session_scope() as s:
        s.add(OwnerAction(by_account_id=only_owner().id, action="del_note", account_id=bea.id))
    r = post(owner_web, "/owner/accounts/status", account_id=str(bea.id), action="suspend", reason="Spam calls",
             drawn=drawn)
    assert "saved=suspended" in r.headers["location"]
    with db.session_scope() as s:
        assert s.get(User, bea.id).status == "suspended"


def close_rows(user_id: int) -> int:
    return count(OwnerAction, OwnerAction.account_id == user_id, OwnerAction.action == "close")


def test_a_close_writes_its_row_with_the_mark_and_a_retry_adds_none(make_user):
    from app.services import account

    user = make_user()
    held = account.MARK_RECORD.set("close")
    try:
        assert account.mark_delete(user.id)["marked"] is True
        assert account.mark_delete(user.id)["marked"] is True  # a retry: already marked
    finally:
        account.MARK_RECORD.reset(held)
    assert record() == [("close", user.id, None, None)]


def test_a_mark_that_fails_writes_no_close_row(make_user, monkeypatch):
    from app.services import account

    user = make_user()

    def commit(self):
        raise RuntimeError("the commit failed")

    with monkeypatch.context() as patched:
        patched.setattr(Session, "commit", commit)
        held = account.MARK_RECORD.set("close")
        try:
            with pytest.raises(RuntimeError):
                account.mark_delete(user.id)
        finally:
            account.MARK_RECORD.reset(held)
    assert record() == []
    with db.session_scope() as s:
        assert s.get(User, user.id).delete_started_at is None


def test_closing_an_account_marked_already_writes_one_close_row_under_its_lock(make_user, monkeypatch):
    from app.services import account

    user = make_user()
    assert account.mark_delete(user.id)["marked"] is True  # a page's delete that stopped: marked, no close row
    assert record() == []
    locked, real = [], account.lock_user

    def lock(s, uid):
        locked.append(uid)
        return real(s, uid)

    monkeypatch.setattr(account, "lock_user", lock)
    held = account.MARK_RECORD.set("close")
    try:
        assert account.mark_delete(user.id)["marked"] is True
        assert account.mark_delete(user.id)["marked"] is True  # a second close command: never a second row
    finally:
        account.MARK_RECORD.reset(held)
    assert close_rows(user.id) == 1 and locked == [user.id, user.id]


def test_a_page_s_delete_mark_writes_no_record_row_a_guard(make_user):
    """Guard: with MARK_RECORD unset (a page's delete, the retries) the mark writes no record row."""
    from app.services import account

    user = make_user()
    assert account.mark_delete(user.id)["marked"] is True and record() == []


def test_the_close_command_writes_one_close_row_with_no_owner(make_user, capsys):
    user = make_user()
    code = close_account.confirm_code(user)
    assert close_account.main([str(user.id), close_account.CONFIRM, code]) == 0
    capsys.readouterr()
    assert record() == [("close", user.id, None, None)]


# ---------------------------------------------------------------- D35: migration 0019

def _sqlite_at(name: str) -> str:
    return f"sqlite:///{(Path(tempfile.mkdtemp(dir=TEST_DIR)) / name).as_posix()}"


def _owner_columns(engine) -> list:
    with engine.connect() as c:
        return [(col["name"], col["nullable"]) for col in inspect(c).get_columns("owner_action")]


def test_0019_up_down_and_up_on_sqlite_over_written_rows():
    address = _sqlite_at("record.db")
    cfg = alembic_config(address)
    command.upgrade(cfg, "0018")
    engine = make_engine(address)
    stamp = "2026-12-01 09:00:00.000000"
    old = (1, 1, "suspend", 7, "spam", stamp)
    try:
        with engine.begin() as c:
            c.execute(sql_text("INSERT INTO owner_action (id, by_account_id, action, account_id, reason, created_at) "
                               "VALUES (:i, :b, :a, :n, :r, :t)"),
                      dict(zip(("i", "b", "a", "n", "r", "t"), old)))
        engine.dispose()
        command.upgrade(cfg, "0019")
        assert ("by_account_id", True) in _owner_columns(engine)
        with engine.begin() as c:
            c.execute(sql_text("INSERT INTO owner_action (by_account_id, action, account_id, created_at) "
                               "VALUES (NULL, 'close', 8, :t), (1, 'del_note', 9, :t)"), {"t": stamp})
        with pytest.raises(Exception, match="CHECK"), engine.begin() as c:
            c.execute(sql_text("INSERT INTO owner_action (by_account_id, action, account_id, created_at) "
                               "VALUES (1, 'ban', 7, :t)"), {"t": stamp})
        with engine.connect() as c:
            assert c.execute(sql_text("SELECT count(*) FROM owner_action")).scalar() == 3
            assert {k["name"] for k in inspect(c).get_check_constraints("owner_action")} == {"ck_owner_action_action"}
            assert [i["name"] for i in inspect(c).get_indexes("owner_action")] == ["ix_owner_action_account_id"]
        engine.dispose()
        command.downgrade(cfg, "0018")
        assert ("by_account_id", False) in _owner_columns(engine)
        with engine.connect() as c:
            assert [tuple(r) for r in c.execute(sql_text(
                "SELECT id, by_account_id, action, account_id, reason, created_at FROM owner_action"))] == [old]
            assert [i["name"] for i in inspect(c).get_indexes("owner_action")] == ["ix_owner_action_account_id"]
        for bad in ("VALUES (NULL, 'suspend', 7, :t)", "VALUES (1, 'close', 7, :t)"):
            with pytest.raises(Exception, match="NOT NULL|CHECK"), engine.begin() as c:
                c.execute(sql_text(f"INSERT INTO owner_action (by_account_id, action, account_id, created_at) {bad}"),
                          {"t": stamp})
        engine.dispose()
        command.upgrade(cfg, "0019")
        with engine.connect() as c:
            assert c.execute(sql_text("SELECT version_num FROM alembic_version")).scalar() == "0019"
            assert c.execute(sql_text("SELECT count(*) FROM owner_action")).scalar() == 1
    finally:
        engine.dispose()


def test_the_rule_of_0019_is_the_models_list():
    from app import models

    source = (config.ROOT / "migrations" / "versions" / "0019_owner_record.py").read_text(encoding="utf-8")
    assert models.OWNER_RECORDS == ("suspend", "lift", "close", "del_note")
    assert "action IN ('suspend', 'lift', 'close', 'del_note')" in source
    assert OwnerAction.__table__.c.by_account_id.nullable is True


# ---------------------------------------------------------------- D36: the close command's dry run and code

def run(capsys, *argv: str) -> tuple[int, str, str]:
    status = close_account.main(list(argv))
    out, err = capsys.readouterr()
    return status, out, err


def marked(user_id: int):
    with db.session_scope() as s:
        return s.get(User, user_id).delete_started_at


def test_a_bare_number_is_a_dry_run_that_prints_the_account_and_the_command_and_changes_nothing(make_user, capsys, import_clock):
    user = make_user(email="close.me@example.com", name="Close Me Person")
    for on, kg in (("2026-05-01", "80"), ("2026-05-02", "81")):
        assert "error" not in services.log_bodyweight(user.id, {"kg": kg, "date": on}, "web")
    with db.session_scope() as s:
        row = s.get(User, user.id)
        joined, seen = row.created_at.date().isoformat(), row.last_seen_at
    status, out, err = run(capsys, str(user.id))
    assert status == 0 and err == ""
    seen_word = seen.date().isoformat() if seen else "never"
    assert out.splitlines() == [
        f"Account {user.id}: joined {joined}, last seen {seen_word}, 2 entries, active. Nothing done.",
        f"To close it: python -m app.close_account {user.id} --confirm {close_account.confirm_code(row)}"]
    assert "close.me@example.com" not in out and "Close Me Person" not in out
    assert marked(user.id) is None and record() == []


def test_a_wrong_code_closes_nothing_and_exits_2(make_user, capsys):
    user = make_user()
    status, out, err = run(capsys, str(user.id), "--confirm", "00000000")
    assert status == 2 and out == "" and f"that code is not account {user.id}'s" in err
    assert marked(user.id) is None and record() == []


def test_the_code_belongs_to_the_account_row_not_its_number(make_user):
    one, other = make_user(), make_user()
    with db.session_scope() as s:
        a, b = s.get(User, one.id), s.get(User, other.id)
        same = User(id=a.id, provider=a.provider, subject="user_01SOMEONE_NEW", created_at=a.created_at + DAY)
        codes = {close_account.confirm_code(a), close_account.confirm_code(b), close_account.confirm_code(same)}
        assert close_account.confirm_code(a) == close_account.confirm_code(s.get(User, one.id))
    assert len(codes) == 3 and all(len(code) == 8 for code in codes)


@pytest.mark.parametrize("argv", [("1", "--confirm"), ("1", "--yes", "abc"), ("1", "abc", "--confirm"),
                                  ("--confirm", "abc", "1"), ("1", "--confirm", "a", "b")])
def test_anything_but_a_number_or_a_number_confirm_and_a_code_is_the_usage(make_user, capsys, argv):
    """Guard: anything the command does not take is refused with its usage, as before; only the usage's words
    change."""
    status, out, err = run(capsys, *argv)
    assert status == 2 and out == "" and err.strip() == close_account.USAGE


def test_the_owner_s_own_account_is_refused_in_the_dry_run_too_a_guard(make_user, capsys):
    """Guard: the owner's own account is refused before anything else, a bare number included."""
    config.use_settings(settings(owner_user_id="user_01OWNER"))
    owner = make_user(subject="user_01OWNER")
    status, out, err = run(capsys, str(owner.id))
    assert status == 2 and out == "" and "the owner's own" in err and marked(owner.id) is None


# ---------------------------------------------------------------- D37: open goals

def body_goal(user, weight, by: str = "claude", **extra) -> dict:
    on = (users.today_for(user) + timedelta(days=200)).isoformat()
    return goals.set_goal(user.id, {"kind": "bodyweight", "target_value": weight, "target_date": on,
                                    "start_value": 90, **extra}, by)


def test_a_new_goal_and_a_reopen_past_the_cap_are_refused_and_nothing_is_set(make_user, monkeypatch):
    monkeypatch.setattr(goals, "GOALS_OPEN", 3)
    user = make_user()
    made = [body_goal(user, weight) for weight in (100, 110, 120)]
    assert all("error" not in r for r in made), made
    r = body_goal(user, 130)
    assert (r["error"], r["message"], r["fix"]) == (
        "too_many_goals", "3 goals are open, the most an account keeps. Nothing was set.",
        "Mark a goal hit or dropped (goal_id and status), then set this one.")
    assert "error" not in goals.set_goal(user.id, {"goal_id": made[0]["id"], "status": "dropped"}, "claude")
    assert "error" not in body_goal(user, 130)
    r = goals.set_goal(user.id, {"goal_id": made[0]["id"], "status": "open"}, "claude")  # a reopen past the cap
    assert r["error"] == "too_many_goals"
    assert count(Goal, Goal.status == "open") == 3 and count(Goal) == 4


def test_the_same_goal_again_at_the_cap_is_the_duplicate_not_a_refusal_a_guard(make_user, monkeypatch):
    """Guard: the same goal again within the duplicate window is the first one back, never a new goal."""
    monkeypatch.setattr(goals, "GOALS_OPEN", 1, raising=False)  # raising=False: main has no cap
    user = make_user()
    first = body_goal(user, 100)
    again = body_goal(user, 100)
    assert "error" not in again and again["id"] == first["id"] and count(Goal) == 1


def test_the_open_goals_words_and_the_cap():
    from tests import text_rules

    r = goals.too_many_goals()
    assert goals.GOALS_OPEN == 100
    assert r["message"] == "100 goals are open, the most an account keeps. Nothing was set."
    assert web.GOAL_ERROR_WORDS[("too_many_goals", None)] == (
        "100 goals are open, the most an account keeps: mark one hit or dropped, then set this one.")
    for line in (r["message"], r["fix"], web.GOAL_ERROR_WORDS[("too_many_goals", None)]):
        assert text_rules.check(line, text_rules.MESSAGE) == [], line


def test_the_goals_page_shows_its_own_line_for_a_new_goal_past_the_cap(client, monkeypatch):
    monkeypatch.setattr(goals, "GOALS_OPEN", 1)
    sign_in(client)
    by = (today_of(only_user()) + timedelta(days=60)).isoformat()
    form = {"kind": "bodyweight", "target_value": "75", "target_date": by, "start_value": "80"}
    assert post(client, "/goals", **form).status_code == 303
    r = post(client, "/goals", **{**form, "target_value": "74"})
    assert r.status_code == 400
    assert web.GOAL_ERROR_WORDS[("too_many_goals", None)] in r.text and "Nothing was set." not in r.text
    assert count(Goal) == 1


def test_a_reopen_past_the_cap_on_the_goals_page_shows_the_same_line(client, monkeypatch):
    monkeypatch.setattr(goals, "GOALS_OPEN", 1)
    sign_in(client)
    user = only_user()
    by = (today_of(user) + timedelta(days=60)).isoformat()
    first = goals.set_goal(user.id, {"kind": "bodyweight", "target_value": 75, "target_date": by, "start_value": 80},
                           "web")
    assert "error" not in goals.set_goal(user.id, {"goal_id": first["id"], "status": "dropped"}, "web")
    assert "error" not in goals.set_goal(user.id, {"kind": "bodyweight", "target_value": 74, "target_date": by,
                                                   "start_value": 80}, "web")
    r = post(client, f"/goals/{first['id']}/status", status="open",
             revision=str(revision_of("goal", first["id"])))
    assert r.status_code == 400 and web.GOAL_ERROR_WORDS[("too_many_goals", None)] in r.text
    assert count(Goal, Goal.status == "open") == 1


# ---------------------------------------------------------------- D32: an undo that puts a USDA food back

def edited_usda_entry(user_id: int, fdc_id: int) -> int:
    """A food entry logged from a cached USDA food, then edited to the person's own number: the edit clears the USDA
    id and keeps the entry as it was as a version, which an undo puts back. Returns the entry's id."""
    with db.session_scope() as s:
        s.add(cached_food(fdc_id, db.utcnow()))
        entry = usda_entry(user_id, fdc_id)
        s.add(entry)
        s.flush()
        entry_id = entry.id
    edited = services.edit_entry(user_id, "food_entry", entry_id, {"kcal": 250}, "claude")
    assert "error" not in edited, edited
    with db.session_scope() as s:
        assert s.get(FoodEntry, entry_id).usda_fdc_id is None
    return entry_id


def test_an_undo_that_puts_back_a_usda_food_takes_its_share_lock(make_user):
    """D32: under the person's lock, an undo whose put-back values name a USDA food share-locks the cached food, as a
    food write does (usda.hold_statement), so the clean-up cannot delete it under the undo."""
    user = make_user()
    entry_id = edited_usda_entry(user.id, 4343)
    with caught() as seen:
        undone = services.restore_entry(user.id, "food_entry", entry_id, "claude", undo_edit=True)
    assert undone.get("undone") is True, undone
    held = [st for st in seen if st.startswith("SELECT usda_food.fdc_id") and st.endswith("FOR SHARE")]
    assert held == [_pg(usda.hold_statement([4343]))]
    with db.session_scope() as s:
        assert s.get(FoodEntry, entry_id).usda_fdc_id == 4343


def test_an_undo_with_no_usda_food_takes_no_share_lock_a_guard(make_user):
    """Guard: an undo whose values name no USDA food asks for no food's lock."""
    user = make_user()
    entry = services.log_food(user.id, {"entries": [{"description": "Toast", "kcal": 120}]}, "claude")
    entry_id = entry["entries"][0]["id"]
    assert "error" not in services.edit_entry(user.id, "food_entry", entry_id, {"kcal": 150}, "claude")
    with caught() as seen:
        assert services.restore_entry(user.id, "food_entry", entry_id, "claude", undo_edit=True)["undone"] is True
    assert not [st for st in seen if "FOR SHARE" in st]


def test_an_undo_over_a_food_already_gone_still_undoes_with_its_numbers_a_guard(make_user):
    """Guard: the clean-up deleted the cached food after the edit: the undo makes no USDA request, refuses nothing, and
    puts the entry's own numbers back, the USDA id among them."""
    user = make_user()
    entry_id = edited_usda_entry(user.id, 4344)
    with db.session_scope() as s:
        s.execute(UsdaFood.__table__.delete().where(UsdaFood.fdc_id == 4344))
    undone = services.restore_entry(user.id, "food_entry", entry_id, "claude", undo_edit=True)
    assert undone.get("undone") is True and "error" not in undone, undone
    with db.session_scope() as s:
        row = s.get(FoodEntry, entry_id)
        assert (row.kcal, row.usda_fdc_id, row.grams, row.source) == (100, 4344, 100, "usda")


# ---------------------------------------------------------------- D32: the share lock and the cache write in one order

def test_the_share_lock_takes_its_foods_in_fdc_id_order():
    statement = _pg(usda.hold_statement([3, 1, 2]))
    assert statement.startswith("SELECT usda_food.fdc_id") and statement.endswith("FOR SHARE")
    assert "ORDER BY usda_food.fdc_id FOR SHARE" in statement


def test_the_cache_writes_its_foods_in_fdc_id_order_and_keeps_the_search_s_list_as_usda_gave_it(monkeypatch):
    """D32: a write of two foods and a search storing the same two lock them in one order (fdc_id), so neither waits
    on the other in a circle on Postgres. The search's list keeps USDA's order (relevance)."""
    written, real = [], usda._upsert

    def upsert(s, model, key, values):
        written.append((model, values[key], values.get("fdc_ids")))
        return real(s, model, key, values)

    monkeypatch.setattr(usda, "_upsert", upsert)
    found = [usda._parsed(banana(fdc_id)) for fdc_id in (30, 10, 20)]  # the foods as a search gives them
    usda._cache(found, "oats")
    assert [fdc_id for model, fdc_id, _ in written if model is UsdaFood] == [10, 20, 30]
    assert [ids for model, _, ids in written if model is UsdaSearch] == ["[30, 10, 20]"]
    with db.session_scope() as s:
        assert s.get(UsdaSearch, "oats").fdc_ids == "[30, 10, 20]"
        assert sorted(s.scalars(select(UsdaFood.fdc_id))) == [10, 20, 30]


# ---------------------------------------------------------------- D34: 1,000 sets a row takes

def thousand_sets() -> list[dict]:
    """Rows of sessions a row takes, holding exactly ITEMS_MAX sets after times: each session at most SESSION_SETS'
    most, each set item at most TIMES' most, one session a day."""
    from app import rules

    most, times = rules.SESSION_SETS[1], imports.TIMES[1]
    assert (imports.ITEMS_MAX, most, times) == (1000, 60, 20)  # the numbers the shapes below are built on
    rows, left, day = [], imports.ITEMS_MAX, 1
    while left:
        sets = min(most, left)
        rows.append(ti.lift(ti.ago(day), *[("Deadlift", 100, 5, times)] * (sets // times)))
        left, day = left - sets, day + 1
    assert sum(imports._counted(s) for r in rows for s in r["sets"]) == imports.ITEMS_MAX
    return rows


def test_1000_sets_after_times_in_sessions_a_row_takes_are_all_taken_and_one_more_is_the_call_s_refusal(
        make_user, import_clock):
    """D34: at the cap, with every session one a row takes, nothing is refused, the whole call or any row; one set
    more is the whole call's refusal."""
    user = make_user(time_zone=ti.ZONE)
    rows = thousand_sets()
    r = ti.imp(user, *rows, dry=True)
    assert "error" not in r, r
    assert r["failed"] == [] and r["counts"]["lift_session"]["written"] == len(rows), r["counts"]
    rows[-1]["sets"].append({"exercise": "Deadlift", "weight": 100, "reps": 5})
    before = ti.everything()
    r = ti.imp(user, *rows, dry=True)
    assert r["error"] == "items_out_of_range"
    assert r["message"] == "These rows hold 1,001 sets and food entries. The most in one call is 1,000."
    assert ti.everything() == before


# ---------------------------------------------------------------- D35: the close row in the mark's own transaction

def test_a_close_on_an_account_marked_already_looks_and_writes_in_the_lock_s_session_and_transaction(
        make_user, monkeypatch):
    """D35: for an account marked already, the look for a close row and the row's insert run in the session and the
    transaction in which mark_delete's lock_user took the lock, so two close commands cannot both find none and both
    write one. A look or an insert in a transaction of its own fails here."""
    from app.services import account

    user = make_user()
    assert account.mark_delete(user.id)["marked"] is True  # a page's delete that stopped: marked, no close row
    locked, looked, written = [], [], []
    real = account.lock_user

    def lock(s, uid):
        found = real(s, uid)
        locked.append((s, s.get_transaction()))
        return found

    def on_execute(state):
        if state.is_select and "owner_action" in str(state.statement):
            looked.append((state.session, state.session.get_transaction()))

    def on_flush(session, context, instances):
        if any(isinstance(row, OwnerAction) for row in session.new):
            written.append((session, session.get_transaction()))

    monkeypatch.setattr(account, "lock_user", lock)
    event.listen(Session, "do_orm_execute", on_execute)
    event.listen(Session, "before_flush", on_flush)
    held = account.MARK_RECORD.set("close")
    try:
        assert account.mark_delete(user.id)["marked"] is True
    finally:
        account.MARK_RECORD.reset(held)
        event.remove(Session, "do_orm_execute", on_execute)
        event.remove(Session, "before_flush", on_flush)
    assert len(locked) == 1 and locked[0][1] is not None
    assert looked == locked and written == locked
    assert close_rows(user.id) == 1


# ---------------------------------------------------------------- D32: the two races on the food delete itself

def on_the_food_delete(monkeypatch, act) -> list:
    """calllog.sweep_delete hooked for the food delete only (the search delete runs as it is): act runs once, after the
    food pick and before the delete. Returns the list of the keys the food delete was given."""
    real, seen = calllog.sweep_delete, []

    def hooked(key, picked, *args, **kwargs):
        if key.class_ is UsdaFood and not seen:
            seen.append(sorted(picked))
            act()
        return real(key, picked, *args, **kwargs)

    monkeypatch.setattr(calllog, "sweep_delete", hooked)
    return seen


def old_foods(*fdc_ids: int) -> None:
    with db.session_scope() as s:
        s.add_all(cached_food(fdc_id, db.utcnow() - timedelta(days=usda.CACHE_DAYS + 1)) for fdc_id in fdc_ids)


def test_a_food_named_by_an_entry_between_the_food_pick_and_the_food_delete_stays(make_user, monkeypatch):
    """D32: the delete checks each picked food again for an entry naming it: the entry written after the pick keeps
    the food. 4343, picked beside it and named by nothing, goes, so the delete did run on the picked keys."""
    user = make_user()
    old_foods(4242, 4343)

    def named():
        with db.session_scope() as s:
            s.add(usda_entry(user.id, 4242))

    seen = on_the_food_delete(monkeypatch, named)
    assert calllog._delete_food_caches(db.utcnow()) == [True, True]
    assert seen == [[4242, 4343]] and foods() == [4242]


def test_a_food_stored_again_between_the_food_pick_and_the_food_delete_stays(monkeypatch):
    """D32: the delete checks each picked food's age again: one a lookup stored again after the pick stays. 4343,
    picked beside it and not stored again, goes."""
    old_foods(4242, 4343)

    def stored():
        with db.session_scope() as s:
            s.execute(update(UsdaFood).where(UsdaFood.fdc_id == 4242).values(fetched_at=db.utcnow()))

    seen = on_the_food_delete(monkeypatch, stored)
    assert calllog._delete_food_caches(db.utcnow()) == [True, True]
    assert seen == [[4242, 4343]] and foods() == [4242]


# ---------------------------------------------------------------- D35: a close row and the suspend form

def test_a_close_row_does_not_make_the_suspend_form_out_of_date(owner_web, make_user):
    """D29's newest record counts suspend and lift only: a close row (no owner on it) written after the form was drawn
    is not a change of status."""
    bea = make_user(email="bea@example.com")
    page = owner_web.get(f"/owner/accounts?account={bea.id}").text
    drawn = page.split('name="drawn" value="')[1].split('"')[0]
    with db.session_scope() as s:
        s.add(OwnerAction(by_account_id=None, action="close", account_id=bea.id))
    r = post(owner_web, "/owner/accounts/status", account_id=str(bea.id), action="suspend", reason="Spam calls",
             drawn=drawn)
    assert "saved=suspended" in r.headers["location"]
    with db.session_scope() as s:
        assert s.get(User, bea.id).status == "suspended"
