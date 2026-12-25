"""After "Stop keeping my health data", or the delete, no row with the account's number is left by a call that was under
way (consent-and-policy.md, K1). Every order of the two against a call's own log row, for a chat call and a web write,
on the old tables and on the switched stores. Synthetic data only; no network; in-process clients only."""

import contextvars
import threading
import time
from datetime import timedelta

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.dialects import postgresql

from app import calllog, db, mcp_server, services, web
from app.models import Base, CallLog
from app.services import account, body, common, consent
from tests.conftest import claims, sign
from tests.test_consent_web import post
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import NOW, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

SOON = timedelta(seconds=1)
# What stays with the account by design: the record of the choices, the two note choices (off), and the emptied receipts
KEPT = {"consent_event", "memory_choice", "fitness_receipt"}


STORES = [pytest.param("old", marks=pytest.mark.old_side), "switched"]


@pytest.fixture(params=STORES)
def account_id(request, monkeypatch):
    """An account on the old tables, then one with every store switched, and a clock that moves."""
    if request.param == "switched":
        _, clock = request.getfixturevalue("switched")
    else:
        clock = [NOW]
        monkeypatch.setattr(db, "utcnow", lambda: clock[0])
    uid = request.getfixturevalue("make_user")(time_zone="UTC").id
    return uid, clock


def held(uid) -> set:
    """The tables that hold a row with this account's number, but for what stays by design."""
    with db.new_session() as s:
        there = set(inspect(s.connection()).get_table_names())
        return {t.name for t in Base.metadata.sorted_tables if t.name in there and "user_id" in t.c
                and s.execute(select(t.c.user_id).where(t.c.user_id == uid)).first() is not None} - KEPT


def row(row_id) -> CallLog:
    with db.new_session() as s:
        return s.get(CallLog, row_id)


def rows() -> list:
    with db.new_session() as s:
        return list(s.scalars(select(CallLog).order_by(CallLog.id)))


def apart(work, *args):
    """work as another request runs it: with nothing of the call under way in its context."""
    return contextvars.Context().run(work, *args)


def erase(uid):
    assert apart(account.purge, uid)["purged"] is True


def delete(uid):
    assert apart(account.delete_account, uid)["deleted"] is True


def take_back(uid):
    assert apart(consent.take_back, uid, "health") == {"changed": ["health"]}


# ---------------------------------------------------------------- the orders, one step at a time

STOP = [take_back, erase]


def orders(steps: int, call: int = 3):
    """Every order of the call's steps and the other side's, each side's own kept: tuples of c and s."""
    if not steps or not call:
        return [("s",) * steps + ("c",) * call]
    return [("s", *rest) for rest in orders(steps - 1, call)] + [("c", *rest) for rest in orders(steps, call - 1)]


def run_in(order, uid, clock, caller, others):
    """The call and the other side, one step each in this order. The call was let in before either began."""
    began, others = clock[0], iter(others)
    needs = mcp_server.MCP_NEEDS if caller == "claude" else common.Needs(True, True, consent.BOXES[:2])
    context = common.CALL.set(common.Call("log_bodyweight", caller, uid, needs))
    made = {}

    def start():
        made["row"] = calllog.start("log_bodyweight", began, uid, caller, "kg")

    def work():
        try:
            services.log_bodyweight(uid, {"kg": 80}, caller)
        except common.AccountChanged:
            pass

    def finish():
        calllog.finish(made["row"], 5, True, None, 10, "written")

    steps = iter((start, work, finish))
    try:
        for side in order:
            clock[0] += SOON
            next(steps)() if side == "c" else next(others)(uid)
    finally:
        common.CALL.reset(context)
    return made["row"]


@pytest.mark.parametrize("caller", ["claude", "web"])
@pytest.mark.parametrize("order", orders(2), ids="".join)
def test_no_order_of_a_call_and_the_stop_leaves_the_number(account_id, order, caller):
    uid, clock = account_id
    made = row(run_in(order, uid, clock, caller, STOP))
    assert held(uid) == set()
    assert (made.user_id, made.ok, made.outcome) == (None, True, "written")  # the row itself is kept, and finished


@pytest.mark.parametrize("caller", ["claude", "web"])
@pytest.mark.parametrize("order", orders(1), ids="".join)
def test_no_order_of_a_call_and_the_delete_leaves_the_number(account_id, order, caller):
    uid, clock = account_id
    made = row(run_in(order, uid, clock, caller, [delete]))
    assert held(uid) == set() and made is not None
    assert (made.user_id, made.ok) == (None, True)


@pytest.mark.parametrize("after", [None, "given again"])
def test_a_call_begun_before_the_stop_never_brings_the_number_back(account_id, after):
    uid, clock = account_id
    began = clock[0]
    clock[0] += SOON
    for step in STOP:
        step(uid)
    if after:
        clock[0] += SOON
        assert consent.agree(uid, ["health"]) == {"changed": ["health"]}
    clock[0] += SOON
    assert row(calllog.start("get_log", began, uid, "claude", "days")).user_id is None
    assert row(calllog.refused_row("get_log", began, "too_many_reads", uid)).user_id is None
    # A call that begins now: with the yes given again, the number is back; without, it is not
    assert row(calllog.start("get_log", clock[0], uid, "claude", "days")).user_id == (uid if after else None)


def test_the_number_is_written_while_the_person_keeps_health_data_here(account_id, make_user):
    uid, clock = account_id
    assert row(calllog.start("log", clock[0], uid, "claude", "kind")).user_id == uid
    assert row(calllog.refused_row("log", clock[0], "too_many_writes", uid)).user_id == uid
    assert consent.take_back(uid, "assistant") == {"changed": ["assistant"]}  # box 3 alone: the log goes on
    clock[0] += SOON
    assert row(calllog.start("log", clock[0], uid, "web", "kind")).user_id == uid
    other = make_user(agreed=False, subject="user_01NOYES").id  # never given, so nothing was stopped
    assert row(calllog.start("agree", clock[0], other, "web", "")).user_id == other
    assert row(calllog.start("whoami", clock[0], None, "claude", "")).user_id is None


@pytest.mark.parametrize("ends", ["commit", "rollback"])
def test_a_row_waits_for_an_erase_under_way(make_user, ends):
    """The erase holds the person's lock: the row waits for it, then says what holds after it."""
    uid = make_user().id
    began = db.utcnow() + timedelta(hours=1)  # only the box decides, never the time
    held_now, release, made, failures = threading.Event(), threading.Event(), [], []

    def stop():
        try:
            with db.session_scope() as s:
                consent.take_back(uid, "health", s)
                held_now.set()
                assert release.wait(10)
                if ends == "rollback":
                    raise RuntimeError("the stop failed")
        except RuntimeError:
            pass
        except Exception as exc:  # reported by the test
            failures.append(exc)

    stopping = threading.Thread(target=stop)
    stopping.start()
    assert held_now.wait(10)
    calling = threading.Thread(target=lambda: made.append(calllog.start("log", began, uid, "claude", "kind")))
    calling.start()
    time.sleep(0.4)
    assert made == []
    release.set()
    stopping.join(20)
    calling.join(20)
    assert not failures and made[0] is not None
    assert row(made[0]).user_id == (None if ends == "commit" else uid)


def test_on_postgres_the_row_takes_the_lock_its_foreign_key_takes():
    said = " ".join(str(calllog._share_statement(7).compile(dialect=postgresql.dialect())).split())
    assert said.endswith("FOR KEY SHARE") and 'FROM "user"' in said  # lock_user's FOR UPDATE and it wait for each other
    assert str(common.lock_statement("postgresql", 7).compile(dialect=postgresql.dialect())).endswith("FOR UPDATE")


def test_a_lost_row_never_costs_the_call(account_id, monkeypatch):
    uid, clock = account_id

    def broken(*_):
        raise RuntimeError("no lock")

    monkeypatch.setattr(calllog, "_account_of", broken)
    assert calllog.start("log", clock[0], uid, "web", "kind") is None
    assert calllog.refused_row("log", clock[0], "too_many_writes", uid) is None


# ---------------------------------------------------------------- whole calls

def stop_at(monkeypatch, where, name, uid):
    """The person stops just before the call's next use of where.name."""
    real, done = getattr(where, name), []

    def stops(*args, **kwargs):
        if not done:
            done.append(True)
            monkeypatch.setattr(where, name, real)
            assert apart(web.stop_health, uid)["purged"] is True
        return getattr(where, name)(*args, **kwargs)

    monkeypatch.setattr(where, name, stops)
    return done


@pytest.mark.parametrize("function, sent", [("log", {"kind": "bodyweight", "details": {"kg": 80}, "key": "one-key-0001"}),
                                            ("get_log", {}), ("whoami", {}), ("send_feedback", {"text": "hello"}),
                                            ("save_routine", {"name": "Push", "lifts": [
                                                {"exercise": "Bench Press", "sets": 3, "reps": 5}]})])
@pytest.mark.parametrize("where, name", [(calllog, "start"), (calllog, "finish"), (common, "lock_user")])
@pytest.mark.parametrize("stores", STORES)
def test_a_whole_chat_call_caught_by_the_stop(request, monkeypatch, stores, function, sent, where, name):
    if stores == "switched":
        client, token, uid, _ = request.getfixturevalue("site")
    else:
        client, token = request.getfixturevalue("make_client")(), sign(claims())
        uid = only_user().id
    before = len(rows())
    done = stop_at(monkeypatch, where, name, uid)
    out = call(client, token, function, **sent)
    assert done or name == "lock_user"  # a read takes no lock
    if done and name == "start":
        assert function in ("get_log", "whoami") or out["error"] == "consent_required"
    if done:
        assert held(uid) == set()
    last = rows()[-1]
    assert len(rows()) == before + 1 and last.function == function and last.error_code != calllog.IN_PROGRESS


@pytest.mark.parametrize("where, name", [(calllog, "start"), (calllog, "finish"), (common, "lock_user")])
@pytest.mark.parametrize("stores", STORES)
def test_a_whole_web_write_caught_by_the_stop(request, monkeypatch, stores, where, name):
    if stores == "switched":
        client, _, uid, _ = request.getfixturevalue("site")
    else:
        client = request.getfixturevalue("web_client")()
        sign_in(client)
        uid = only_user().id
        where = body if name == "lock_user" else where  # the old weigh-in took the lock's name in at its import
    done = stop_at(monkeypatch, where, name, uid)
    r = post(client, f"/day/{db.utcnow().date().isoformat()}/weigh-in", kg="80")
    assert done and r.status_code == 303
    assert held(uid) == set()
    assert rows()[-1].function == "log_bodyweight"
