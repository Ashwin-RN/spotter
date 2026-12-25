"""The delete order, the mark and its retry (contract consent-and-policy.md, K2: decisions 18, 19, 25, 29 and 30).

The mark first, then the provider, then the rows; a fault after the mark leaves it, the account is refused on every
page, and the retry finishes it at start (both arms of create_app), in the clean-up's daily group and at sign-in.
Also users.find_user and users.create_user apart, and calllog.refused_row.

The first finished call of a process runs the clean-up's daily group, which finishes every marked account. So every
test here starts with the daily group swept (_swept now), and a test that wants the group sets it due itself.
"""

import asyncio
import re
import tempfile
import threading
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from app import calllog, config, db, services, users, web, web_auth, weight_store
from app.main import create_app
from app.models import CallLog, ConsentEvent, OwnerAction, User
from tests.live import Bodyweight
from app.services import account, consent

from .conftest import TEST_DIR, settings
from .test_web import (  # noqa: F401 - fixtures
    WEB, calls, client, only_user, post, seam, session_of, sign_in, user_count, web_client,
)

NOT_FINISHED_YET = ("Not finished yet. Your account is closed to every use now, and Spotter finishes deleting it at its "
                    "next try.")
SECRET = "password=hunter2 at db.internal"  # an error's text: never in a log line or a page
OWNER = "user_01OWNER"


@pytest.fixture(autouse=True)
def _daily_group_swept(monkeypatch):
    """The daily group is not due: no finished call in a test finishes a marked account unless the test says so."""
    monkeypatch.setattr(calllog, "_swept", db.utcnow())
    monkeypatch.setattr(calllog, "_retry", None)


def daily_group_due(monkeypatch) -> None:
    monkeypatch.setattr(calllog, "_swept", None)


@pytest.fixture
def provider_delete(monkeypatch):
    """The seam's delete_identity, recorded. `fail` makes it raise that exception; `seen` records, at each call,
    whether the account asked for was marked then."""
    state = {"subjects": [], "fail": None, "seen": []}

    async def fake(subject):
        state["subjects"].append(subject)
        with db.session_scope() as s:
            row = s.scalar(select(User).where(User.subject == subject))
            state["seen"].append(None if row is None else row.delete_started_at is not None)
        if state["fail"] is not None:
            raise state["fail"]

    monkeypatch.setattr(web_auth, "delete_identity", fake)
    return state


def row_of(user_id: int) -> User | None:
    with db.session_scope() as s:
        return s.get(User, user_id)


def weigh_ins() -> int:
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(Bodyweight))


def marked_user(make_user, subject: str | None = None) -> User:
    """An agreed account with one weigh-in, marked for delete as the page marks it."""
    user = make_user(subject=subject) if subject else make_user()
    assert "error" not in services.log_bodyweight(user.id, {"kg": "80"}, "web")
    assert account.mark_delete(user.id) == {"marked": True, "subject": user.subject}
    assert row_of(user.id).delete_started_at is not None
    return user


# ---------------------------------------------------------------- the order on the page

def test_the_mark_comes_first_then_the_provider_then_the_rows(client, provider_delete):
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.log_bodyweight(uid, {"kg": "80"}, "web")
    assert only_user().delete_started_at is None
    r = post(client, "/settings/delete")
    assert r.status_code == 200 and "Your account is deleted" in r.text
    assert provider_delete["subjects"] == ["user_01WEB"] and provider_delete["seen"] == [True]  # marked by then
    assert user_count() == 0 and weigh_ins() == 0
    with db.session_scope() as s:
        assert s.scalars(select(ConsentEvent)).all() == []  # the record of the choices goes with the account


def test_a_provider_failure_leaves_the_mark_and_every_row(client, provider_delete):
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.log_bodyweight(uid, {"kg": "80"}, "web")
    provider_delete["fail"] = web_auth.DeleteFailed("ServerError")
    r = post(client, "/settings/delete")
    assert r.status_code == 502 and NOT_FINISHED_YET in r.text
    assert row_of(uid).delete_started_at is not None and weigh_ins() == 1
    assert session_of(client).get("user_id") == uid  # still signed in, and refused everywhere


def test_a_repeat_post_on_a_marked_account_is_refused_and_calls_nothing(client, provider_delete, monkeypatch):
    sign_in(client)
    provider_delete["fail"] = web_auth.DeleteFailed("ServerError")
    assert post(client, "/settings/delete").status_code == 502
    sent = []
    monkeypatch.setattr(services, "delete_account", lambda *a: sent.append(a) or {"deleted": True, "rows": {}})
    monkeypatch.setattr(account, "mark_delete", lambda *a: sent.append(a) or {"marked": True, "subject": ""})
    provider_delete["fail"] = None
    r = post(client, "/settings/delete")
    assert r.status_code == 403 and NOT_FINISHED_YET in r.text
    assert provider_delete["subjects"] == ["user_01WEB"] and sent == [] and user_count() == 1


def path_of(path: str) -> str:
    """A page's address with a value in each of its parts."""
    values = {"date": date(2026, 12, 1).isoformat(), "food_id": "1", "routine_id": "1", "program_id": "1",
              "kind": "bodyweight", "entry_id": "1", "lift": "back-squat", "goal_id": "1"}
    return re.sub(r"\{(\w+)\}", lambda m: values[m.group(1)], path)


def test_every_page_and_the_owner_s_answer_a_marked_account_with_the_fixed_words(web_client, provider_delete):
    client = web_client(owner_user_id="user_01WEB")
    sign_in(client)
    uid = only_user().id
    assert account.mark_delete(uid)["marked"] is True
    token = session_of(client)["csrf"]
    rows = [*web.PAGES, *web.OWNER_PAGES]
    assert ("/settings/export", web.export_page, ["POST"]) in rows and ("/settings/delete", web.delete_account_page,
                                                                         ["GET", "POST"]) in rows
    for path, _, methods in rows:
        for method in methods:
            data = {"csrf_token": token} if method == "POST" else None
            r = client.request(method, path_of(path), data=data)
            assert r.status_code == 403 and NOT_FINISHED_YET in r.text, (method, path, r.status_code)
            assert 'id="auto-time-zone"' not in r.text  # no time-zone form posting to a refused page
    assert provider_delete["subjects"] == [] and row_of(uid) is not None and calls(uid) == []


def test_a_suspended_and_marked_account_gets_the_fixed_words_first(client, provider_delete):
    sign_in(client)
    uid = only_user().id
    with db.session_scope() as s:
        s.get(User, uid).status = "suspended"
    assert account.mark_delete(uid)["marked"] is True
    for path in ("/settings/delete", "/today"):
        r = client.get(path)
        assert r.status_code == 403 and NOT_FINISHED_YET in r.text, path


# ---------------------------------------------------------------- the retry

def test_the_retry_at_sign_in_finishes_the_one_account_asked_for(make_user, provider_delete):
    one, two = marked_user(make_user), marked_user(make_user)
    assert account.finish_deletes(one.id) == {"finished": [one.id], "left": []}
    assert row_of(one.id) is None and row_of(two.id) is not None
    assert provider_delete["subjects"] == [one.subject]


def test_the_retry_in_the_daily_group_finishes_every_marked_account(make_user, provider_delete, monkeypatch):
    one, two = marked_user(make_user), marked_user(make_user)
    calllog.sweep()  # not due: nothing
    assert row_of(one.id) is not None and provider_delete["subjects"] == []
    daily_group_due(monkeypatch)
    calllog.sweep()
    assert row_of(one.id) is None and row_of(two.id) is None and weigh_ins() == 0
    assert sorted(provider_delete["subjects"]) == sorted([one.subject, two.subject])


def test_a_failed_retry_in_the_daily_group_still_marks_the_group_swept(make_user, provider_delete, monkeypatch):
    one = marked_user(make_user)
    provider_delete["fail"] = web_auth.DeleteFailed("ServerError")
    daily_group_due(monkeypatch)
    calllog.sweep()
    assert row_of(one.id).delete_started_at is not None and calllog._swept is not None and calllog._retry is None


def test_a_finished_call_by_anyone_runs_the_daily_retry(make_user, provider_delete, monkeypatch):
    one = marked_user(make_user)
    other = make_user()
    daily_group_due(monkeypatch)
    row_id = calllog.start("log_bodyweight", db.utcnow(), other.id)
    calllog.finish(row_id, 1, True, None, 1)
    assert row_of(one.id) is None and provider_delete["subjects"] == [one.subject]


def wait_for_retry(client: TestClient) -> None:
    """Wait, through the app's own loop, for its start-up retry to end."""
    task = client.app.state.delete_retry

    async def done() -> None:
        await asyncio.wait_for(asyncio.shield(task), 10)

    client.portal.call(done)


@pytest.mark.parametrize("arm", [{}, {"authkit_domain": None}], ids=["mcp set up", "mcp not set up"])
def test_the_retry_at_start_runs_in_both_arms_of_create_app(make_client, make_user, provider_delete, arm):
    one, two = marked_user(make_user), marked_user(make_user)
    kept = make_user()
    client = make_client(**arm)
    assert (settings(**arm).problem is None) == (arm == {})
    wait_for_retry(client)
    assert row_of(one.id) is None and row_of(two.id) is None and row_of(kept.id) is not None
    assert sorted(provider_delete["subjects"]) == sorted([one.subject, two.subject])
    assert client.get("/health").status_code == 200


@pytest.mark.old_side
def test_the_retry_at_start_never_makes_a_sqlite_file(make_client, logs):
    absent = Path(tempfile.mkdtemp(dir=TEST_DIR)) / "absent.db"
    client = make_client(database_url=f"sqlite:///{absent.as_posix()}")
    try:
        wait_for_retry(client)
        assert client.get("/health").status_code == 200
    finally:
        db.dispose()
    assert not absent.exists() and "delete retry" not in logs.text


def test_a_start_with_no_database_is_refused_and_makes_no_sqlite_file(make_client):
    absent = Path(tempfile.mkdtemp(dir=TEST_DIR)) / "absent.db"
    try:
        with pytest.raises(weight_store.WrongWriter):
            make_client(database_url=f"sqlite:///{absent.as_posix()}")
    finally:
        db.dispose()
    assert not absent.exists()


def test_the_start_waits_for_no_retry(provider, make_user, provider_delete, monkeypatch):
    marked_user(make_user)
    started, release, ended = threading.Event(), threading.Event(), threading.Event()

    def slow(user_id=None, stop=None):
        started.set()
        release.wait(5)
        ended.set()
        return {"finished": [], "left": []}

    monkeypatch.setattr(account, "finish_deletes", slow)
    client = TestClient(create_app(settings(), fetch=provider.fetch))
    client.__enter__()
    try:
        assert started.wait(5)
        assert client.get("/health").status_code == 200 and not ended.is_set()  # it serves while the retry runs
    finally:
        release.set()
        client.__exit__(None, None, None)
    assert ended.is_set()


def test_at_shutdown_a_retry_in_its_thread_ends_before_the_app_does(provider, make_user, provider_delete,
                                                                     monkeypatch):
    marked_user(make_user)
    started, ended = threading.Event(), threading.Event()

    def slow(user_id=None, stop=None):
        started.set()
        threading.Event().wait(0.3)
        ended.set()
        return {"finished": [], "left": []}

    monkeypatch.setattr(account, "finish_deletes", slow)
    client = TestClient(create_app(settings(), fetch=provider.fetch))
    client.__enter__()
    assert started.wait(5)
    client.__exit__(None, None, None)
    assert ended.is_set()  # cancelled, and awaited: no thread outlives its app


def test_no_such_user_at_the_provider_counts_as_done(make_user, monkeypatch, logs):
    import workos

    async def gone(subject):
        raise workos.NotFoundError("User not found", status_code=404)

    monkeypatch.setattr(web_auth, "_delete_user", gone)
    one = marked_user(make_user)
    assert account.finish_deletes() == {"finished": [one.id], "left": []}
    assert row_of(one.id) is None and "already gone" in logs.text


def test_an_account_already_gone_counts_as_finished(make_user, provider_delete, monkeypatch):
    one = marked_user(make_user)
    real = account.delete_account

    def raced(user_id):
        real(user_id)  # another try finished it first
        return real(user_id)

    monkeypatch.setattr(account, "delete_account", raced)
    assert account.finish_deletes(one.id) == {"finished": [one.id], "left": []}


def test_a_delete_running_on_the_page_is_left_to_it(make_user, provider_delete):
    one = marked_user(make_user)
    with account.deleting(one.id):
        assert account.finish_deletes() == {"finished": [], "left": [one.id]}
        assert account.finish_deletes(one.id) == {"finished": [], "left": [one.id]}
    assert provider_delete["subjects"] == [] and row_of(one.id) is not None
    assert account.finish_deletes() == {"finished": [one.id], "left": []}


def test_a_delete_running_on_the_page_is_released_however_it_ends(make_user, provider_delete):
    one = marked_user(make_user)
    with pytest.raises(RuntimeError):
        with account.deleting(one.id):
            raise RuntimeError("stopped")
    assert account.finish_deletes() == {"finished": [one.id], "left": []}


def test_with_a_loop_running_nothing_runs_and_the_account_comes_back_left(make_user, provider_delete):
    one = marked_user(make_user)

    async def on_the_loop():
        return account.finish_deletes(one.id), account.finish_deletes(), account.finish_one(one.id, one.subject)

    asked, every, single = asyncio.run(on_the_loop())
    assert asked == {"finished": [], "left": [one.id]} and every == {"finished": [], "left": []}
    assert single["error"] == "not_finished" and single["step"] == "provider"
    assert provider_delete["subjects"] == [] and row_of(one.id) is not None


def test_a_stop_leaves_every_account_not_yet_begun(make_user, provider_delete, monkeypatch):
    one, two = marked_user(make_user), marked_user(make_user)
    stop = threading.Event()
    stop.set()
    assert account.finish_deletes(None, stop) == {"finished": [], "left": []}
    assert account.finish_deletes(one.id, stop) == {"finished": [], "left": [one.id]}
    assert provider_delete["subjects"] == []
    stop.clear()

    async def stopping(subject):  # the shutdown comes while the first account is in hand
        provider_delete["subjects"].append(subject)
        stop.set()

    monkeypatch.setattr(web_auth, "delete_identity", stopping)
    assert account.finish_deletes(None, stop) == {"finished": [one.id], "left": [two.id]}
    assert row_of(one.id) is None and row_of(two.id) is not None


def test_a_rows_failure_on_the_retry_leaves_the_mark(make_user, provider_delete, monkeypatch, logs):
    one = marked_user(make_user)

    def broken(user_id):
        raise RuntimeError(SECRET)

    monkeypatch.setattr(account, "delete_account", broken)
    assert account.finish_deletes() == {"finished": [], "left": [one.id]}
    assert row_of(one.id).delete_started_at is not None and weigh_ins() == 1
    assert "RuntimeError" in logs.text and "hunter2" not in logs.text


def test_no_retry_log_line_holds_an_error_s_text(make_user, provider_delete, monkeypatch, logs, make_client):
    one = marked_user(make_user, subject="user_01SECRETSUBJECT")
    provider_delete["fail"] = RuntimeError(SECRET)
    assert account.finish_deletes() == {"finished": [], "left": [one.id]}  # at sign-in
    daily_group_due(monkeypatch)
    calllog.sweep()  # the daily group
    wait_for_retry(make_client())  # at start
    monkeypatch.setattr(account, "finish_deletes", lambda *a: (_ for _ in ()).throw(RuntimeError(SECRET)))
    wait_for_retry(make_client())  # a fault of the retry itself, at start
    daily_group_due(monkeypatch)
    calllog.sweep()  # and in the daily group
    assert provider_delete["subjects"] == [one.subject] * 3
    assert logs.text.count("RuntimeError") >= 5
    assert "hunter2" not in logs.text and "db.internal" not in logs.text and "SECRETSUBJECT" not in logs.text
    assert row_of(one.id).delete_started_at is not None


def test_the_reason_on_the_owner_s_record_is_cleared_and_the_rest_kept(make_user, provider_delete):
    config.use_settings(settings(owner_user_id=OWNER))
    owner = make_user(subject=OWNER)
    other = make_user()
    done = services.set_account_status(owner, {"account_id": other.id, "action": "suspend", "reason": "Spam calls"})
    assert done["changed"] is True
    kept = make_user()
    assert services.set_account_status(owner, {"account_id": kept.id, "action": "suspend", "reason": "Kept"})["changed"]
    assert account.mark_delete(other.id)["marked"] is True
    assert account.finish_deletes() == {"finished": [other.id], "left": []}
    with db.session_scope() as s:
        record = [(r.by_account_id, r.action, r.account_id, r.reason, r.created_at is not None)
                  for r in s.scalars(select(OwnerAction).order_by(OwnerAction.id))]
    assert record == [(owner.id, "suspend", other.id, None, True), (owner.id, "suspend", kept.id, "Kept", True)]


def test_delete_account_s_rows_are_unchanged_and_the_reason_goes_in_the_same_transaction(make_user, monkeypatch):
    config.use_settings(settings(owner_user_id=OWNER))
    owner = make_user(subject=OWNER)
    other = make_user()
    services.set_account_status(owner, {"account_id": other.id, "action": "suspend", "reason": "Spam calls"})
    result = account.delete_account(other.id)
    assert set(result["rows"]) == {"user", "lift_session", "bodyweight", "measurement", "goal", "saved_food",
                                   "food_entry", "cardio_entry", "routine", "program", "lift_set"}
    with db.session_scope() as s:
        assert s.scalar(select(OwnerAction.reason)) is None
    # A fault after the reason is cleared rolls the reason back with the rows.
    third = make_user()
    services.set_account_status(owner, {"account_id": third.id, "action": "suspend", "reason": "Held"})

    def broken(self, instance):
        raise RuntimeError("stopped")

    with monkeypatch.context() as patched:
        patched.setattr(Session, "expunge", broken)  # the step after the reason's update
        with pytest.raises(RuntimeError):
            account.delete_account(third.id)
    with db.session_scope() as s:
        # SQLite may hand the new row the deleted one's id: the newest record row is the third's.
        assert s.scalar(select(OwnerAction.reason).where(OwnerAction.account_id == third.id)
                        .order_by(OwnerAction.id.desc()).limit(1)) == "Held"
        assert s.get(User, third.id) is not None


def test_the_mark_keeps_its_first_time(make_user, provider_delete):
    user = make_user()
    account.mark_delete(user.id)
    first = row_of(user.id).delete_started_at
    account.mark_delete(user.id)
    assert row_of(user.id).delete_started_at == first
    assert account.mark_delete(user.id + 999)["error"] == "no_account"


# ---------------------------------------------------------------- find and create apart (decision 30)

def test_find_user_finds_and_never_inserts_or_refreshes(make_user):
    assert users.find_user("user_01NOBODY") is None and user_count() == 0
    made = make_user(subject="user_01FOUND", email="old@example.com")
    before = row_of(made.id)
    found = users.find_user("  user_01FOUND  ")
    assert found.id == made.id and found.email == "old@example.com"
    after = row_of(made.id)
    assert (after.last_seen_at, after.updated_at) == (before.last_seen_at, before.updated_at)
    for subject in (None, "", "   ", "x" * 256, 42):
        assert users.find_user(subject) is None
    assert user_count() == 1


def test_create_user_makes_one_row_with_no_yes(app_settings):
    made = users.create_user("user_01NEWONE", "asha@example.com", "Asha", "https://issuer.example")
    assert isinstance(made, User) and (made.subject, made.email, made.name) == ("user_01NEWONE", "asha@example.com",
                                                                                "Asha")
    assert user_count() == 1 and consent.state(made.id) == {box: None for box in consent.BOXES}
    again = users.create_user("user_01NEWONE", "other@example.com", None)
    assert again.id == made.id and again.email == "asha@example.com" and user_count() == 1  # as it is


def test_create_user_checks_the_subject_and_the_cap(app_settings):
    assert users.create_user(None, None, None)["error"] == "no_subject"
    assert users.create_user("x" * 256, None, None)["error"] == "no_subject"
    config.use_settings(settings(signups_per_day=1))
    assert users.signups_closed() is None
    assert isinstance(users.create_user("user_01A", None, None), User)
    assert users.signups_closed()["error"] == "signups_closed"
    assert users.create_user("user_01B", None, None)["error"] == "signups_closed"
    assert isinstance(users.create_user("user_01A", None, None), User)  # an existing row is still found
    config.use_settings(settings(signups_per_day=0))
    assert users.create_user("user_01C", None, None)["error"] == "signups_closed" and user_count() == 1
    config.use_settings(settings())
    assert users.signups_closed() is None  # no cap set: nothing counted


def test_create_user_in_the_caller_s_transaction_goes_with_its_yeses(app_settings):
    with db.new_session() as s:
        made = users.create_user("user_01TX", None, None, s=s)
        assert consent.agree(made.id, consent.BOXES, s)["changed"] == list(consent.BOXES)
        s.rollback()
    assert user_count() == 0
    with db.session_scope() as s:
        made = users.create_user("user_01TX", None, None, s=s)
        consent.agree(made.id, consent.BOXES, s)
    assert user_count() == 1 and consent.can_share(made.id)


def test_refresh_user_writes_what_changed_and_never_erases(make_user):
    made = make_user(subject="user_01R", email="old@example.com", name="Old")
    fresh = users.refresh_user(made, "new@example.com", None, "https://issuer.example")
    assert (fresh.email, fresh.name, fresh.issuer) == ("new@example.com", "Old", "https://issuer.example")
    assert (row_of(made.id).email, row_of(made.id).name) == ("new@example.com", "Old")
    gone = User(id=made.id + 999, provider="workos", subject="user_01GONE")
    assert users.refresh_user(gone, "a@example.com", None) is gone and user_count() == 1


# ---------------------------------------------------------------- a refused call's row (decision 19)

def test_a_refused_row_holds_the_function_the_time_and_the_refusal_only(app_settings):
    held = calllog.REQUEST_ID.set("abcdef0123456789")
    try:
        at = db.utcnow()
        row_id = calllog.refused_row("whoami", at, "consent_required")
    finally:
        calllog.REQUEST_ID.reset(held)
    with db.session_scope() as s:
        row = s.get(CallLog, row_id)
        values = {c.name: getattr(row, c.name) for c in CallLog.__table__.c if c.name != "id"}
    assert values == {"function": "whoami", "started_at": at, "ms": 0, "ok": False, "error_code": "consent_required",
                      "result_bytes": 0, "user_id": None, "request_id": None, "caller": None, "tried": None,
                      "outcome": "refused", "step": "account", "frame": None, "notes": None}
    assert calllog.STEPS["consent_required"] == "account"


def test_a_refused_row_is_a_finished_call_and_runs_the_daily_retry(make_user, provider_delete, monkeypatch):
    one = marked_user(make_user)
    daily_group_due(monkeypatch)
    assert calllog.refused_row("whoami", db.utcnow(), "consent_required") is not None
    assert row_of(one.id) is None


def test_a_refused_row_the_database_cannot_take_is_lost_quietly(monkeypatch, logs):
    def down():
        raise RuntimeError(SECRET)

    monkeypatch.setattr(db, "session_scope", down)
    assert calllog.refused_row("whoami", db.utcnow(), "consent_required") is None
    assert "RuntimeError" in logs.text and "hunter2" not in logs.text
