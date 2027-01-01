"""Security part 2, the account pages (docs/contracts/security-part-2.md, package D: D27 to D30, and the third rule
of D16).

Delete pressed twice, the delete gate and a sign-in while the delete runs, and the retry under the same hold (D27);
a delete remembered before its commit, so a hold from before it is refused and a sign-in after it is stamped later
(D16); both take-backs for a suspended person, and the erase's failures on the suspended page (D28 with D7); the old
suspend form (D29); the accounts page's limit (D30).

No outside request: the provider's delete, the code exchange (a test's seam replaces it again) and USDA are replaced
here. A test that holds on the base of this item says so in its docstring ("Guard").
"""

import re
import threading
import time
from contextlib import contextmanager
from datetime import timedelta

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import calllog, db, services, users, web, web_auth
from app.models import OwnerAction, User
from tests.live import Bodyweight
from app.services import account, common, consent, owner, usda

from .test_account_status import OWNER, REASON, is_suspended_page, status_of, suspend, suspended_web  # noqa: F401
from .test_owner_accounts import NOW, fixed, owner_client  # noqa: F401
from .test_web import CONTACT, client, only_user, post, seam, session_of, sign_in, web_client  # noqa: F401


@pytest.fixture(autouse=True)
def no_outside(monkeypatch):
    """No request leaves the test: the provider's delete, the code exchange and USDA."""
    async def deleted(subject):
        return None

    async def no_exchange(code, verifier=None):
        raise AssertionError("an exchange reached the provider")

    def no_usda(*args, **kwargs):
        raise AssertionError("a request reached USDA")

    monkeypatch.setattr(web_auth, "delete_identity", deleted)
    monkeypatch.setattr(web_auth, "exchange", no_exchange)
    monkeypatch.setattr(usda, "urlopen", no_usda)


@pytest.fixture(autouse=True)
def no_daily_group(monkeypatch):
    """No finished call finishes a marked account unless the test says so (as tests/test_account_delete.py)."""
    monkeypatch.setattr(calllog, "_swept", db.utcnow())
    monkeypatch.setattr(calllog, "_retry", None)


def weigh_ins(uid: int) -> int:
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(Bodyweight).where(Bodyweight.user_id == uid))


def mark(uid: int) -> None:
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == uid).values(delete_started_at=db.utcnow()))


@pytest.fixture
def policy_client(web_client):
    """A client of an app whose policy settings are set, so a /consent post goes through policy_gated."""
    return web_client(operator_name="Asha Example", operator_city="Testpur", operator_state="Teststate",
                      contact_email=CONTACT)


def user_count() -> int:
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(User))


# ---------------------------------------------------------------- D27: Delete pressed twice

def test_the_hold_is_test_and_set_and_only_the_block_that_took_it_lets_it_go():
    with account.deleting(7) as first:
        with account.deleting(7) as second:
            assert (first, second) == (True, False)
        assert account.deleting_now(7)  # the second block did not release the first one's hold
    assert not account.deleting_now(7)


def _press_while_held(client, uid):
    with account.deleting(uid):  # the first press, still running
        r = post(client, "/settings/delete", key="b" * 32)
        still = account.deleting_now(uid)
    return r, still


def test_a_second_press_before_the_mark_is_told_being_deleted_and_keeps_the_first_hold(client):
    sign_in(client)
    uid = only_user().id
    r, still = _press_while_held(client, uid)
    assert r.status_code == 409 and "Being deleted" in r.text and "Your account is being deleted now." in r.text
    assert "Nothing more to do here. Once it is done, everything you logged is gone." in r.text
    assert "Not finished" not in r.text and still
    assert 'action="/sign-out"' in r.text  # a session to end
    assert only_user().delete_started_at is None  # nothing ran


def test_a_second_press_after_the_mark_is_told_being_deleted_not_not_finished(client):
    sign_in(client)
    uid = only_user().id
    mark(uid)
    r, still = _press_while_held(client, uid)
    assert r.status_code == 409 and "Your account is being deleted now." in r.text
    assert "Not finished" not in r.text and still


def test_the_delete_gate_while_the_delete_runs_gets_being_deleted_with_sign_out(client):
    sign_in(client)
    uid = only_user().id
    mark(uid)
    with account.deleting(uid):
        r = client.get("/today")
    assert r.status_code == 409 and "Being deleted" in r.text and 'action="/sign-out"' in r.text
    r = client.get("/today")  # the delete stopped: the fixed words, as before
    assert r.status_code == 403 and "Not finished" in r.text


def test_a_sign_in_while_the_account_s_delete_runs_gets_being_deleted_with_no_sign_out(client):
    sign_in(client)
    uid = only_user().id
    client.cookies.clear()
    with account.deleting(uid):
        r = sign_in(client)
    assert r.status_code == 409 and "Being deleted" in r.text and "Your account is being deleted now." in r.text
    assert 'action="/sign-out"' not in r.text  # the sign-in ended the session already
    assert session_of(client) == {} and only_user().id == uid and only_user().delete_started_at is None


def test_a_clean_up_claim_after_the_sign_in_read_the_row_is_told_being_deleted(client, monkeypatch):
    """The retry claims the hold just after the sign-in read the marked row: the sign-in's own claim finds it held and
    says so. Before, the sign-in looked at the hold apart from its claim, and told the person "Not finished" while the
    delete ran."""
    sign_in(client)
    uid = only_user().id
    mark(uid)
    client.cookies.clear()
    real = users.find_user

    def found_then_claimed(subject):
        row = real(subject)
        with account._running_lock:
            account._running.add(uid)  # the retry claims right after the read
        return row

    monkeypatch.setattr(users, "find_user", found_then_claimed)
    try:
        r = sign_in(client)
    finally:
        with account._running_lock:
            account._running.discard(uid)
    assert r.status_code == 409 and "Being deleted" in r.text and "Not finished" not in r.text
    assert only_user().id == uid  # left to the block that holds it


def test_a_marked_account_s_sign_in_finishes_the_delete_under_its_own_claim(client, monkeypatch):
    sign_in(client)
    uid = only_user().id
    mark(uid)
    client.cookies.clear()
    seen, real = [], account.finish_one

    def finish(user_id, subject):
        seen.append(account.deleting_now(user_id))
        return real(user_id, subject)

    monkeypatch.setattr(account, "finish_one", finish)
    r = sign_in(client)
    assert r.status_code == 200 and "Your account is deleted" in r.text
    assert seen == [True] and not account.deleting_now(uid)
    assert user_count() == 0


def test_a_sign_in_s_claim_on_an_account_gone_since_its_read_says_gone_and_lets_the_claim_go():
    assert account.finish_at_sign_in(987654) is account.GONE and not account.deleting_now(987654)


def test_an_unmarked_account_s_sign_in_lets_its_claim_go_before_it_goes_on(client, monkeypatch):
    """Guard: the sign-in's claim on an account that is not marked is let go before the sign-in goes on."""
    sign_in(client)
    uid = only_user().id
    client.cookies.clear()
    held, real = [], users.refresh_user

    def refresh(user, *args, **kwargs):
        held.append(uid in account._running)
        return real(user, *args, **kwargs)

    monkeypatch.setattr(users, "refresh_user", refresh)
    r = sign_in(client)
    assert r.status_code == 303 and held == [False] and session_of(client)[web.USER] == uid


def test_finish_deletes_claims_the_hold_around_each_account(make_user, monkeypatch):
    user = make_user()
    mark(user.id)
    seen, real = [], account.finish_one

    def held(user_id, subject):
        seen.append(account.deleting_now(user_id))
        return real(user_id, subject)

    monkeypatch.setattr(account, "finish_one", held)
    assert account.finish_deletes() == {"finished": [user.id], "left": []}
    assert seen == [True] and not account.deleting_now(user.id)


@pytest.mark.parametrize("marked", [True, False], ids=["marked", "not marked"])
def test_the_sign_in_reads_the_row_under_its_own_claim(client, monkeypatch, marked):
    """D27: a sign-in claims, then reads the row: at that read its claim is held, so a clean-up's claim landing then is
    refused and leaves the account to the sign-in. A sign-in that read the row and then claimed would hold nothing at
    its read, and the clean-up's claim would land."""
    sign_in(client)
    uid = only_user().id
    if marked:
        mark(uid)
    client.cookies.clear()
    inside, seen, clean_up = threading.local(), [], []
    real_finish, real_session = account.finish_at_sign_in, db.new_session

    def finish(user_id):
        inside.on = True
        try:
            return real_finish(user_id)
        finally:
            inside.on = False

    def session(*args, **kwargs):
        if getattr(inside, "on", False) and not seen:  # the sign-in's first read of the row
            seen.append(uid in account._running)
            with account.deleting(uid) as first:  # the clean-up's claim lands now
                clean_up.append(first)
        return real_session(*args, **kwargs)

    monkeypatch.setattr(account, "finish_at_sign_in", finish)
    monkeypatch.setattr(db, "new_session", session)
    r = sign_in(client)
    assert seen == [True] and len(clean_up) == 1 and not clean_up[0]
    if marked:
        assert r.status_code == 200 and "Your account is deleted" in r.text and user_count() == 0
    else:
        assert r.status_code == 303 and session_of(client)[web.USER] == uid and not account.deleting_now(uid)


@contextmanager
def a_sign_in_claim_held(uid: int):
    """A sign-in's own claim (finish_at_sign_in, in a thread of its own), held at its read of the row until go_on is
    set or the block ends. Yields (go_on, the sign-in's answers)."""
    inside, go_on, answers = threading.Event(), threading.Event(), []
    signing = threading.Thread(target=lambda: answers.append(account.finish_at_sign_in(uid)))

    def at_read(conn, cursor, statement, *args):
        if threading.current_thread() is signing and not inside.is_set():
            inside.set()
            go_on.wait(10)

    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", at_read)
    signing.start()
    try:
        assert inside.wait(5)
        yield go_on, answers
    finally:
        go_on.set()
        signing.join(10)
        event.remove(engine, "before_cursor_execute", at_read)


def test_a_press_meeting_a_sign_in_s_claim_deletes_once_the_claim_goes(client):
    """D27: a sign-in's claim on an account that is not marked says nothing is being deleted: a Delete press meeting it
    waits for it, then claims and deletes. Before, it was told Being deleted with nothing being deleted."""
    sign_in(client)
    uid = only_user().id
    with a_sign_in_claim_held(uid) as (go_on, answers):
        threading.Timer(0.3, go_on.set).start()
        r = post(client, "/settings/delete", key="d" * 32)
    assert answers == [account.NOT_MARKED]
    assert r.status_code == 200 and "Your account is deleted" in r.text and user_count() == 0


def test_a_press_meeting_a_sign_in_s_claim_past_the_pool_s_wait_gets_busy(client, monkeypatch):
    """D27 with D2: past the pool's wait the press gets the Busy page (503), never Being deleted, and nothing ran."""
    monkeypatch.setattr(db, "POOL_TIMEOUT", 0.2)
    sign_in(client)
    uid = only_user().id
    with a_sign_in_claim_held(uid):
        r = post(client, "/settings/delete", key="d" * 32)
    assert r.status_code == 503 and "Busy" in r.text and "Being deleted" not in r.text
    assert only_user().delete_started_at is None


def test_a_sign_in_meeting_another_sign_in_s_claim_waits_for_it(make_user):
    user = make_user()
    with a_sign_in_claim_held(user.id) as (go_on, answers):
        threading.Timer(0.3, go_on.set).start()
        assert account.finish_at_sign_in(user.id) is account.NOT_MARKED
    assert answers == [account.NOT_MARKED] and not account.deleting_now(user.id)


def test_a_sign_in_meeting_another_sign_in_s_claim_past_the_wait_gets_busy(client, monkeypatch):
    sign_in(client)
    uid = only_user().id
    client.cookies.clear()
    monkeypatch.setattr(db, "POOL_TIMEOUT", 0.2)
    with a_sign_in_claim_held(uid):
        r = sign_in(client)
    assert r.status_code == 503 and "Busy" in r.text and "Being deleted" not in r.text
    assert session_of(client) == {}


def test_a_page_meeting_a_sign_in_s_claim_on_a_marked_account_is_not_told_being_deleted(client):
    """D27: Being deleted only while a delete runs. A sign-in's claim held before its read of the row is not a delete
    yet, so a marked account's page then gets the fixed words of a delete not finished (403), as with no claim."""
    sign_in(client)
    uid = only_user().id
    mark(uid)
    with a_sign_in_claim_held(uid):
        assert not account.deleting_now(uid)
        r = client.get("/today")
    assert r.status_code == 403 and "Being deleted" not in r.text and web.NOT_FINISHED_TITLE in r.text

def test_a_press_meeting_a_sign_in_that_is_finishing_a_delete_is_told_being_deleted(client, monkeypatch):
    """Guard: a sign-in that found the account marked holds a delete's hold while it finishes it: a press then is
    told Being deleted, as one meeting any delete is."""
    sign_in(client)
    uid = only_user().id
    mark(uid)
    inside, go_on = threading.Event(), threading.Event()
    real = account.finish_one

    def finishing(user_id, subject):
        inside.set()
        go_on.wait(10)
        return real(user_id, subject)

    monkeypatch.setattr(account, "finish_one", finishing)
    signing = threading.Thread(target=account.finish_at_sign_in, args=(uid,))
    signing.start()
    try:
        assert inside.wait(5)
        r = post(client, "/settings/delete", key="d" * 32)
    finally:
        go_on.set()
        signing.join(10)
    assert r.status_code == 409 and "Being deleted" in r.text


# ---------------------------------------------------------------- D16: a delete remembered

@pytest.fixture
def admitted_now():
    """The app's Admission in the context, as a route or the retry has it."""
    admission = common.Admission(10, 1.0)
    held = common.ADMISSION.set(admission)
    yield admission
    common.ADMISSION.reset(held)


def test_deletes_are_remembered_as_long_as_a_hold_is_used():
    assert common.DELETES_REMEMBERED == 3600 and common.DELETES_REMEMBERED >= web.HELD_SECONDS


def test_a_delete_is_remembered_before_its_transaction_commits(make_user, admitted_now, monkeypatch):
    user = make_user()
    order, real = [], admitted_now.remember_delete

    def remember(subject, forget_after):
        order.append("remembered")
        return real(subject, forget_after)

    def committed(session):
        order.append("committed")

    monkeypatch.setattr(admitted_now, "remember_delete", remember)
    event.listen(Session, "after_commit", committed)
    try:
        assert account.delete_account(user.id)["deleted"] is True
    finally:
        event.remove(Session, "after_commit", committed)
    assert "remembered" in order and order.index("remembered") < order.index("committed")
    assert admitted_now.deleted_at(user.subject, web.HELD_SECONDS) is not None


def test_a_delete_whose_commit_fails_is_not_remembered(make_user, admitted_now):
    user = make_user()

    def fail(session):
        raise RuntimeError("the commit failed")

    event.listen(Session, "before_commit", fail)
    try:
        with pytest.raises(RuntimeError):
            account.delete_account(user.id)
    finally:
        event.remove(Session, "before_commit", fail)
    assert admitted_now.deleted_at(user.subject, 3600) is None
    with db.session_scope() as s:
        assert s.get(User, user.id) is not None


def test_a_forgotten_delete_puts_back_an_earlier_one_of_the_subject(monkeypatch):
    admission = common.Admission(6, 1.0)
    now = [1000.0]
    monkeypatch.setattr(time, "time", lambda: now[0])
    admission.remember_delete("a", 3600)
    now[0] += 10
    before = admission.remember_delete("a", 3600)  # a second delete of the subject, whose commit then fails
    admission.forget_delete("a", before)
    assert before == 1000.0 and admission.deleted_at("a", 3600) == 1000.0


def test_remembered_deletes_are_dropped_once_older_than_the_hold(monkeypatch):
    admission = common.Admission(6, 1.0)
    now = [1000.0]
    monkeypatch.setattr(time, "time", lambda: now[0])
    admission.remember_delete("a", 60)
    now[0] += 61
    admission.remember_delete("b", 60)
    assert admission._deleted == {"b": 1061.0} and admission.deleted_at("a", 60) is None
    now[0] += 59
    assert admission.deleted_at("b", 60) == 1061.0
    now[0] += 1
    assert admission.deleted_at("b", 60) is None and admission._deleted == {}


def test_a_delete_is_remembered_no_earlier_than_a_second_after_the_last_of_its_subject(monkeypatch):
    """D16, as D21 stamps a sign-out: a second delete of a subject inside one second is stamped a second after the
    first, so it is at or after any sign-in stamped after the first (a whole second past it)."""
    admission = common.Admission(6, 1.0)
    now = [1000.3]
    monkeypatch.setattr(time, "time", lambda: now[0])
    admission.remember_delete("a", 3600)
    now[0] = 1000.6
    assert admission.remember_delete("a", 3600) == 1000.3
    assert admission.deleted_at("a", 3600) == 1001.3
    now[0] = 1005.0
    admission.remember_delete("a", 3600)
    assert admission.deleted_at("a", 3600) == 1005.0  # a later delete keeps its own time
    admission.remember_delete("b", 3600)
    assert admission.deleted_at("b", 3600) == 1005.0  # another subject is not pushed


def test_two_deletes_inside_one_second_refuse_a_hold_copied_between_them(policy_client, monkeypatch):
    """D16: delete, sign in, make, delete, all inside one second. A held cookie copied between the two deletes is
    stamped a second past the first; the second is stamped no earlier, so the copy cannot make the account again."""
    client = policy_client
    now = [float(int(time.time())) + 0.1]  # a real time, frozen: the session's signature and its age read it too
    monkeypatch.setattr(time, "time", lambda: now[0])
    _held(client)
    csrf = session_of(client)["csrf"]
    assert client.post("/consent", data={"terms": "yes", "health": "yes", "csrf_token": csrf}).status_code == 303
    assert post(client, "/settings/delete").status_code == 200 and user_count() == 0
    now[0] += 0.2
    held = _held(client)
    csrf = session_of(client)["csrf"]
    assert client.post("/consent", data={"terms": "yes", "health": "yes", "csrf_token": csrf}).status_code == 303
    assert user_count() == 1
    now[0] += 0.2
    assert post(client, "/settings/delete").status_code == 200 and user_count() == 0
    _restore(client, held)
    r = client.post("/consent", data={"terms": "yes", "csrf_token": csrf})
    assert r.status_code == 303 and r.headers["location"].endswith("/sign-in")
    assert user_count() == 0


def _held(client) -> dict:
    """Signs in as a new person up to the choices page; the held cookie."""
    r = sign_in(client, agree=False)
    assert r.headers["location"].split("?")[0].endswith("/consent")
    return dict(client.cookies)


def _restore(client, cookies: dict) -> None:
    client.cookies.clear()
    for name, value in cookies.items():
        client.cookies.set(name, value, domain=client.base_url.host)


def test_a_hold_from_before_a_delete_of_its_account_is_refused(policy_client):
    """A copied held cookie, posted after the account it made was deleted (within the join window, where nothing else
    stops it): no account is made again."""
    client = policy_client
    held = _held(client)
    csrf = session_of(client)["csrf"]
    assert client.post("/consent", data={"terms": "yes", "health": "yes", "csrf_token": csrf}).status_code == 303
    r = post(client, "/settings/delete")
    assert r.status_code == 200 and "Your account is deleted" in r.text
    _restore(client, held)
    r = client.post("/consent", data={"terms": "yes", "csrf_token": csrf})
    assert r.status_code == 303 and r.headers["location"].endswith("/sign-in")
    assert user_count() == 0 and session_of(client) == {}


def test_a_sign_in_after_a_delete_is_stamped_later_and_makes_the_account(policy_client):
    client = policy_client
    _held(client)
    csrf = session_of(client)["csrf"]
    assert client.post("/consent", data={"terms": "yes", "health": "yes", "csrf_token": csrf}).status_code == 303
    assert post(client, "/settings/delete").status_code == 200
    deleted = client.app.state.admission.deleted_at("user_01WEB", web.HELD_SECONDS)
    assert deleted is not None
    _held(client)
    assert session_of(client)[web.SIGNED_IN_AT] > deleted
    r = post(client, "/consent", terms="yes")
    assert r.status_code == 303 and not r.headers["location"].endswith("/sign-in")
    assert user_count() == 1


def test_a_delete_landing_while_a_held_account_is_made_keeps_nothing(admitted_now, monkeypatch):
    subject, held_at = "user_01HELD", int(time.time()) - 5
    real = consent.agree

    def agree(*args, **kwargs):
        admitted_now.remember_delete(subject, 3600)  # a delete of this subject lands now, after the first look
        return real(*args, **kwargs)

    monkeypatch.setattr(consent, "agree", agree)
    made = web.make_account(subject, "h@example.com", "Held", list(consent.BOXES), held_at, book=web.Signups())
    assert made is web.SIGN_IN_AGAIN
    assert users.find_user(subject) is None


def test_a_delete_landing_while_a_held_post_joins_another_post_s_row_keeps_nothing(admitted_now, make_user,
                                                                                   monkeypatch):
    """The other way in: the insert meets a row another post made a moment ago, with no box 1 (IntegrityError), and a
    delete of the subject lands while the held post gives its boxes. The remembered deletes are looked at just before
    the commit: nothing is given, the hold is refused."""
    subject, held_at = "user_01JOINED", int(time.time()) - 5
    row = make_user(subject=subject, agreed=False)

    def raced(*args, **kwargs):
        raise IntegrityError("INSERT INTO user", {}, Exception("unique"))

    real = consent.agree

    def agree(*args, **kwargs):
        admitted_now.remember_delete(subject, 3600)  # a delete of this subject lands now, after the first look
        return real(*args, **kwargs)

    monkeypatch.setattr(users, "create_user", raced)
    monkeypatch.setattr(consent, "agree", agree)
    assert web.make_account(subject, None, None, list(consent.BOXES), held_at, book=web.Signups()) is web.SIGN_IN_AGAIN
    assert all(at is None for at in consent.state(row.id).values())


def test_a_hold_a_delete_refuses_is_refused_under_the_lock_before_any_work(admitted_now, monkeypatch):
    """The first look, under the sign-up book's lock: nothing is looked up, counted or made."""
    subject, held_at = "user_01EARLY", int(time.time()) - 5
    admitted_now.remember_delete(subject, 3600)

    def no_work(*args, **kwargs):
        raise AssertionError("a refused hold went on to find, count or make")

    monkeypatch.setattr(users, "find_user", no_work)
    monkeypatch.setattr(users, "signups_closed", no_work)
    monkeypatch.setattr(users, "create_user", no_work)
    assert web.make_account(subject, None, None, ["terms"], held_at, book=web.Signups()) is web.SIGN_IN_AGAIN


def test_a_hold_refused_by_a_delete_when_another_post_made_the_row(admitted_now, make_user, monkeypatch):
    """The other way in: the insert meets a row another post made a moment ago (IntegrityError), and a delete of the
    subject was remembered after the hold: nothing is given, the hold is refused."""
    subject, held_at = "user_01RACE", int(time.time()) - 5
    real = users.create_user

    def raced(*args, **kwargs):
        make_user(subject=subject, agreed=False)  # another post made the row
        admitted_now.remember_delete(subject, 3600)
        raise IntegrityError("INSERT INTO user", {}, Exception("unique"))

    monkeypatch.setattr(users, "create_user", raced)
    made = web.make_account(subject, None, None, ["terms"], held_at, book=web.Signups())
    monkeypatch.setattr(users, "create_user", real)
    assert made is web.SIGN_IN_AGAIN
    assert consent.state(users.find_user(subject).id)["terms"] is None  # no yes given


def test_the_hold_is_compared_by_the_subject_as_stored(admitted_now):
    """A held subject with spaces round it is stored stripped; the remembered delete is the stored row's."""
    admitted_now.remember_delete("user_01PAD", 3600)
    made = web.make_account(" user_01PAD ", None, None, ["terms"], int(time.time()) - 5, book=web.Signups())
    assert made is web.SIGN_IN_AGAIN and users.find_user("user_01PAD") is None


# ---------------------------------------------------------------- D28: the take-backs while suspended

def test_a_suspended_person_can_take_back_the_assistant_box(suspended_web):
    client, user, _, _ = suspended_web
    page = client.get("/today")
    assert is_suspended_page(page) and 'action="/settings/stop-assistant#"' in page.text
    assert consent.state(user.id)["assistant"] is not None
    r = post(client, "/settings/stop-assistant", key="c" * 32)
    assert r.status_code == 303 and consent.state(user.id)["assistant"] is None
    landed = client.get(r.headers["location"])
    assert is_suspended_page(landed) and "Stopped. Your AI can no longer read your log" in landed.text
    assert 'action="/settings/stop-assistant#"' not in landed.text  # nothing left to stop


def test_a_suspended_person_can_stop_keeping_health_data_and_it_is_erased(suspended_web):
    client, user, _, _ = suspended_web
    assert 'href="/settings/stop-health"' in client.get("/today").text and weigh_ins(user.id) > 0
    assert client.get("/settings/stop-health").status_code == 200  # the export offer and the erase form
    r = post(client, "/settings/stop-health", key="d" * 32)
    assert r.status_code == 303 and consent.state(user.id)["health"] is None and weigh_ins(user.id) == 0
    landed = client.get(r.headers["location"])
    assert is_suspended_page(landed) and "Your health log is erased." in landed.text
    assert 'href="/settings/stop-health"' not in landed.text  # nothing left to erase
    assert status_of(user.id)[0] == "suspended"  # the account stays suspended


def test_a_suspended_person_s_erase_goes_through_with_the_slots_held(suspended_web, monkeypatch):
    client, user, _, _ = suspended_web
    admission = client.app.state.admission
    key = ("web", user.id)
    for _ in range(admission.per["web"]):
        assert admission._try(key)
    monkeypatch.setattr(admission, "ceiling", 0)  # every app slot held too
    monkeypatch.setattr(admission, "wait", 0.2)
    try:
        r = post(client, "/settings/stop-health")
    finally:
        for _ in range(admission.per["web"]):
            admission.free(key)
    assert r.status_code == 303 and consent.state(user.id)["health"] is None and weigh_ins(user.id) == 0


def test_the_erase_goes_through_while_a_delete_holds_the_account_before_its_mark(client):
    """Guard: the delete hold taken in this process, the mark not yet set: the erase still runs."""
    sign_in(client)
    user = only_user()
    assert "error" not in services.log_bodyweight(user.id, {"kg": 80}, "web")
    with account.deleting(user.id):
        r = post(client, "/settings/stop-health")
    assert r.status_code == 303 and consent.state(user.id)["health"] is None and weigh_ins(user.id) == 0


def test_a_suspended_person_s_skipped_erase_shows_on_the_suspended_page(suspended_web, monkeypatch):
    """D7 with D28: box 2 given again between the take-back and the erase: nothing erased, 409, the suspended page."""
    client, user, _, _ = suspended_web
    real = account.purge

    def given_again(user_id):
        consent.agree(user_id, ["health"])  # another tab gives box 2 again
        return real(user_id)

    monkeypatch.setattr(web.account_checks, "purge", given_again)
    before = weigh_ins(user.id)
    r = post(client, "/settings/stop-health")
    assert r.status_code == 409 and "Account suspended" in r.text and web.NOT_ERASED in r.text
    assert "Your choices" not in r.text and weigh_ins(user.id) == before


def test_a_suspended_person_s_failed_erase_shows_on_the_suspended_page(suspended_web, monkeypatch):
    client, user, _, _ = suspended_web

    def broken(user_id):
        raise RuntimeError("the erase stopped")

    monkeypatch.setattr(web.account_checks, "purge", broken)
    r = post(client, "/settings/stop-health")
    assert r.status_code == 500 and "Account suspended" in r.text and web.NOT_ERASED in r.text
    assert "Your choices" not in r.text and 'href="/settings/stop-health"' in r.text  # pressed again from here


def test_the_suspended_page_offers_only_the_take_backs_the_person_has(web_client, make_user):
    """Guard: with box 3 and box 2 taken back and nothing to erase, the suspended page offers neither."""
    client = web_client(owner_user_id=OWNER)
    owner_row = make_user(subject=OWNER)
    sign_in(client)
    user = only_user_by("user_01WEB")
    consent.take_back(user.id, "assistant")
    consent.take_back(user.id, "health")  # nothing logged: nothing to erase either
    suspend(owner_row, user.id)
    page = client.get("/today")
    assert is_suspended_page(page)
    assert 'action="/settings/stop-assistant' not in page.text and 'href="/settings/stop-health"' not in page.text


def test_the_suspended_page_names_the_take_backs_when_it_shows_one(suspended_web):
    """D28: with a take-back shown, the sentence names what the page now offers."""
    client, user, _, _ = suspended_web
    page = client.get("/today")
    assert is_suspended_page(page) and 'action="/settings/stop-assistant#"' in page.text
    assert "You can still export your data, take back your choices and delete your account." in page.text
    assert "You can still export your data and delete your account." not in page.text


def test_with_no_take_back_shown_the_suspended_page_s_sentence_stays(web_client, make_user):
    """Guard: with neither take-back shown, the sentence is as it was."""
    client = web_client(owner_user_id=OWNER)
    owner_row = make_user(subject=OWNER)
    sign_in(client)
    user = only_user_by("user_01WEB")
    consent.take_back(user.id, "assistant")
    consent.take_back(user.id, "health")
    suspend(owner_row, user.id)
    page = client.get("/today")
    assert is_suspended_page(page) and "You can still export your data and delete your account." in page.text
    assert "take back your choices" not in page.text


def only_user_by(subject: str) -> User | None:
    with db.session_scope() as s:
        found = s.scalar(select(User).where(User.subject == subject))
        if found is not None:
            s.expunge(found)
        return found


# ---------------------------------------------------------------- D29: the old suspend form

def drawn_of(page: str, account_id: int) -> str:
    form = re.search(r'name="account_id" value="%d">\s*<input type="hidden" name="drawn" value="([^"]*)"' % account_id,
                     page)
    return form.group(1)


@pytest.fixture
def owner_and_bea(web_client, make_user):
    client = web_client(owner_user_id="user_01WEB")
    sign_in(client)
    me = only_user()
    bea = make_user(email="bea@example.com", subject="user_01BEA")
    return client, me, bea


def test_an_owner_form_drawn_before_another_change_changes_nothing(owner_and_bea):
    client, me, bea = owner_and_bea
    drawn = drawn_of(client.get("/owner/accounts").text, bea.id)
    assert suspend(me, bea.id)["changed"] is True  # in another tab
    assert services.set_account_status(me, {"account_id": bea.id, "action": "lift"})["changed"] is True
    rows = s_rows()
    r = post(client, "/owner/accounts/status", account_id=str(bea.id), action="suspend", reason=REASON, drawn=drawn)
    assert r.status_code == 303 and r.headers["location"].endswith("?saved=stale")
    assert status_of(bea.id)[0] == "active" and s_rows() == rows
    shown = client.get(r.headers["location"]).text
    assert "Nothing changed. That account was suspended or lifted after this page was drawn. Check it below." in shown


def test_a_double_press_of_one_suspend_form_says_already_suspended_not_out_of_date(owner_and_bea):
    """The second post of one form meets the first's record row: the account is suspended already, the existing
    no-op answer, never "out of date"."""
    client, me, bea = owner_and_bea
    drawn = drawn_of(client.get("/owner/accounts").text, bea.id)
    first = post(client, "/owner/accounts/status", account_id=str(bea.id), action="suspend", reason=REASON, drawn=drawn)
    second = post(client, "/owner/accounts/status", account_id=str(bea.id), action="suspend", reason=REASON,
                  drawn=drawn)
    assert first.headers["location"].endswith("?saved=suspended")
    assert second.headers["location"].endswith("?saved=already_suspended")
    assert status_of(bea.id)[0] == "suspended" and len(s_rows()) == 1


def test_a_form_drawn_after_the_last_change_goes_through(owner_and_bea):
    client, me, bea = owner_and_bea
    assert suspend(me, bea.id)["changed"] is True
    drawn = drawn_of(client.get("/owner/accounts").text, bea.id)
    assert drawn == str(max(s_rows()))
    r = post(client, "/owner/accounts/status", account_id=str(bea.id), action="lift", drawn=drawn)
    assert r.headers["location"].endswith("?saved=lifted") and status_of(bea.id)[0] == "active"


def test_a_suspend_form_with_no_drawn_field_is_taken_as_before(owner_and_bea):
    """Guard: a form drawn before the deploy carries no drawn field."""
    client, me, bea = owner_and_bea
    assert suspend(me, bea.id)["changed"] is True
    assert services.set_account_status(me, {"account_id": bea.id, "action": "lift"})["changed"] is True
    r = post(client, "/owner/accounts/status", account_id=str(bea.id), action="suspend", reason=REASON)
    assert r.headers["location"].endswith("?saved=suspended")


def form_fields(page: str, account_id: int) -> dict:
    """The hidden fields of the one account's form on the page, but the forgery token (post adds it)."""
    start = page.index('name="account_id" value="%d"' % account_id)
    form = page[page.rindex("<form", 0, start):page.index("</form>", start)]
    return {name: value for name, value in re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)">', form)
            if name != "csrf_token"}


def test_a_status_form_posted_from_one_account_s_view_goes_back_to_it(owner_and_bea):
    """D30: a suspend or lift posted from /owner/accounts?account=N comes back to ?account=N with its saved line."""
    client, me, bea = owner_and_bea
    fields_ = form_fields(client.get(f"/owner/accounts?account={bea.id}").text, bea.id)
    r = post(client, "/owner/accounts/status", **fields_, reason=REASON)
    assert r.status_code == 303 and r.headers["location"].endswith(f"/owner/accounts?account={bea.id}&saved=suspended")
    shown = client.get(r.headers["location"]).text
    assert "Account suspended." in shown and f"Account {bea.id} alone is below." in shown
    assert status_of(bea.id)[0] == "suspended"


def test_a_status_form_posted_from_the_list_goes_back_to_the_list(owner_and_bea):
    """Guard: from the page with no account number, back to that page, as before."""
    client, me, bea = owner_and_bea
    fields_ = form_fields(client.get("/owner/accounts").text, bea.id)
    r = post(client, "/owner/accounts/status", **fields_, reason=REASON)
    assert r.headers["location"].endswith("/owner/accounts?saved=suspended")


@pytest.mark.parametrize("sent", ["abc", "", "-1", "1.5"])
def test_a_drawn_field_it_cannot_read_is_out_of_date(make_user, sent):
    me, bea = make_user(), make_user()
    result = services.set_account_status(me, {"account_id": bea.id, "action": "suspend", "reason": "r",
                                              "drawn": sent})
    assert result == {"changed": False, "account_id": bea.id, "status": "active", "stale": True}


def s_rows() -> list[int]:
    with db.session_scope() as s:
        return list(s.scalars(select(OwnerAction.id).order_by(OwnerAction.id)))


@pytest.fixture
def statements():
    seen = []

    def saw(conn, cursor, statement, *args):
        seen.append(" ".join(statement.split()))

    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", saw)
    yield seen
    event.remove(engine, "before_cursor_execute", saw)


def test_the_owner_form_s_drawn_mark_is_read_with_the_status(make_user, statements):
    owner_id, person = make_user().id, make_user()
    with db.session_scope() as s:
        by = s.get(User, owner_id)
    assert "error" not in owner.set_account_status(by, {"account_id": str(person.id), "action": "suspend",
                                                        "reason": "r"})
    newest = max(s_rows())
    statements.clear()
    found = owner.owner_accounts()
    assert found["drawn"] == {person.id: newest, owner_id: 0}
    marks = [st for st in statements if "max(owner_action.id)" in st]
    assert len(marks) == 1 and re.search(r'"?user"?\.status', marks[0])  # one query: the status and its mark
    assert all("drawn" not in line for line in found["accounts"])  # beside the lines, never in them


# ---------------------------------------------------------------- D30: the accounts page's limit

def test_the_page_draws_at_most_accounts_shown_and_counts_them_all(make_user, fixed, monkeypatch):
    monkeypatch.setattr(owner, "ACCOUNTS_SHOWN", 2)
    ids = [make_user(email=f"p{n}@example.com", created_at=NOW - timedelta(days=n),
                     last_seen_at=NOW - timedelta(days=n)).id for n in range(3)]
    found = owner.owner_accounts()
    assert [a["account_id"] for a in found["accounts"]] == ids[:2]
    assert (found["total"], found["seen"]) == (3, 3)  # counts of every account, the one not shown included
    assert set(found["drawn"]) == set(ids[:2])


def test_an_older_account_is_reached_by_its_number(owner_client, make_user, fixed, monkeypatch):
    monkeypatch.setattr(owner, "ACCOUNTS_SHOWN", 1)
    old = make_user(email="old@example.com", created_at=NOW - timedelta(days=9)).id
    make_user(email="new@example.com", created_at=NOW - timedelta(days=1))
    page = owner_client.get("/owner/accounts").text
    assert "old@example.com" not in page
    assert "The newest 1 are below. To see an older one, add ?account= and its number to this page's address." in page
    one = owner_client.get(f"/owner/accounts?account={old}")
    assert one.status_code == 200 and "old@example.com" in one.text and "new@example.com" not in one.text
    assert f"Account {old} alone is below." in one.text and "The newest" not in one.text
    assert f'name="account_id" value="{old}"' in one.text  # its form


def test_every_account_shown_says_nothing_of_a_limit(owner_client, make_user, fixed):
    """Guard."""
    make_user(email="one@example.com")
    page = owner_client.get("/owner/accounts").text
    assert "Every account" in page and "The newest" not in page and "alone is below" not in page


def test_an_account_number_no_account_has_shows_none(owner_client, fixed):
    r = owner_client.get("/owner/accounts?account=987654")
    assert r.status_code == 200 and "No account has the number 987654." in r.text
    assert 'name="account_id"' not in r.text


# ---------------------------------------------------------------- D27 with D2: a sign-in waits on the event loop

def test_a_sign_in_meeting_another_sign_in_s_claim_waits_on_the_event_loop_and_holds_no_worker_thread(
        client, monkeypatch):
    """D27, D2: a sign-in that meets another sign-in's claim waits for it on the event loop, looked at again every
    common.SLOT_POLL up to the pool's wait, as a Delete press does: no worker thread is held or put to sleep meanwhile.
    The sign-in's own work (the row read under its one claim) runs in a worker thread only once the claim is its own."""
    from types import SimpleNamespace

    sign_in(client)
    uid = only_user().id
    client.cookies.clear()
    gone, entered, slept = threading.Event(), [], []
    real_finish = account.finish_at_sign_in

    def finish(user_id):
        entered.append(gone.is_set())  # the other claim already let go when the worker began
        return real_finish(user_id)

    monkeypatch.setattr(account, "finish_at_sign_in", finish)
    monkeypatch.setattr(account, "time", SimpleNamespace(monotonic=time.monotonic,
                                                         sleep=lambda seconds: slept.append(seconds)))
    assert account.take_hold(uid, sign_in=True) is True  # another sign-in's claim

    def let_go():
        gone.set()
        account.let_go(uid)

    threading.Timer(0.3, let_go).start()
    r = sign_in(client)
    assert r.status_code == 303 and session_of(client)[web.USER] == uid
    assert entered == [True] and slept == []
    assert not account.deleting_now(uid) and uid not in account._running


def test_a_sign_in_past_the_wait_on_the_event_loop_gets_busy_and_runs_nothing(client, monkeypatch):
    """D27, D2: past the pool's wait the sign-in answers Busy, as before, and its worker never ran."""
    sign_in(client)
    uid = only_user().id
    client.cookies.clear()
    monkeypatch.setattr(db, "POOL_TIMEOUT", 0.2)
    ran = []
    monkeypatch.setattr(account, "finish_at_sign_in", lambda user_id: ran.append(user_id) or account.BUSY)
    assert account.take_hold(uid, sign_in=True) is True
    try:
        r = sign_in(client)
    finally:
        account.let_go(uid)
    assert r.status_code == 503 and "Busy" in r.text and ran == [] and session_of(client) == {}


def test_a_sign_in_meeting_a_delete_s_hold_is_told_being_deleted_at_once_a_guard(client, monkeypatch):
    """Guard: a delete holds the account: the sign-in is told Being deleted at once, its worker never runs, and the
    delete's hold stays the delete's."""
    sign_in(client)
    uid = only_user().id
    client.cookies.clear()
    ran = []
    monkeypatch.setattr(account, "finish_at_sign_in", lambda user_id: ran.append(user_id) or account.HELD)
    with account.deleting(uid) as first:
        assert first is True
        r = sign_in(client)
        assert account.deleting_now(uid)
    assert r.status_code == 409 and "Being deleted" in r.text and session_of(client) == {}


def test_a_claim_taken_on_the_event_loop_is_let_go_when_its_worker_fails(client, monkeypatch):
    """D27: the claim a sign-in takes on the event loop is let go on every way out, a worker that fails included. A
    guard on the base, where no claim was taken on the event loop."""
    sign_in(client)
    uid = only_user().id
    client.cookies.clear()

    def broken(user_id):
        raise RuntimeError("the worker failed")

    monkeypatch.setattr(account, "finish_at_sign_in", broken)
    with pytest.raises(RuntimeError):
        sign_in(client)
    assert uid not in account._running and not account.deleting_now(uid)


def test_a_claim_whose_worker_never_starts_is_let_go_by_the_web_once_and_the_next_sign_in_goes_through(
        client, monkeypatch):
    """D27 with D2: the claim a sign-in takes on the event loop, when the call into the worker thread fails before
    finish_at_sign_in runs (so nothing took it over), is let go by the web, once: the account's hold is free after,
    and a second sign-in then goes through."""
    sign_in(client)
    uid = only_user().id
    client.cookies.clear()
    monkeypatch.setattr(db, "POOL_TIMEOUT", 0.5)  # a hold left behind answers Busy soon, not after the pool's wait
    real_pool, real_let_go, ran, let_go = web.run_in_threadpool, account.let_go, [], []
    broken = [True]

    async def pool(function, *args, **kwargs):
        if function is account.finish_at_sign_in and broken:
            raise RuntimeError("the worker thread could not be started")
        return await real_pool(function, *args, **kwargs)

    def finish(user_id):
        ran.append(user_id)
        return real_finish(user_id)

    def counted_let_go(user_id):
        let_go.append(user_id)
        return real_let_go(user_id)

    real_finish = account.finish_at_sign_in
    monkeypatch.setattr(account, "finish_at_sign_in", finish)
    monkeypatch.setattr(web, "run_in_threadpool", pool)
    monkeypatch.setattr(account, "let_go", counted_let_go)
    with pytest.raises(RuntimeError, match="could not be started"):
        sign_in(client)
    assert ran == [] and let_go == [uid]
    assert uid not in account._running and uid not in account._signing_in
    assert account.take_hold(uid, sign_in=True) is True  # the hold is free
    real_let_go(uid)
    broken.clear()
    r = sign_in(client)
    assert r.status_code == 303 and session_of(client)[web.USER] == uid
    assert ran == [uid] and uid not in account._running


# ---------------------------------------------------------------- D27 with D2: the claim's hand-over

def test_a_sign_in_cancelled_before_its_worker_took_the_claim_over_leaves_a_press_s_hold_to_the_press(
        make_user, monkeypatch):
    """D27 with D2: a sign-in's request cancelled natively (task.cancel on its asyncio task, as a server sends past its
    shutdown's grace) while its worker has not yet taken the claim over: the web takes the claim back and lets it go;
    a Delete press then takes the hold and marks the account; the worker, run late, finds the claim taken back and does
    nothing: no read, no finish_one, no let-go. The press's hold stays the press's and the account is not deleted."""
    import asyncio

    uid = make_user().id
    entered, release, done = threading.Event(), threading.Event(), threading.Event()
    worker, waited, answers, reads, finished, let_go, cancelled, pressed = [], [], [], [], [], [], [], []
    real_finish, real_finish_one = account.finish_at_sign_in, account.finish_one
    real_let_go, real_session = account.let_go, db.new_session

    def finish(user_id):
        worker.append(threading.get_ident())
        entered.set()
        try:
            waited.append(release.wait(10))  # paused at its entry until the press has marked the account
            answers.append(real_finish(user_id))
            return answers[-1]
        finally:
            done.set()

    def session(*args, **kwargs):
        if worker and threading.get_ident() == worker[0]:
            reads.append(1)
        return real_session(*args, **kwargs)

    def finish_one(user_id, subject):
        finished.append(user_id)
        return real_finish_one(user_id, subject)

    def counted_let_go(user_id):
        let_go.append(user_id)
        return real_let_go(user_id)

    monkeypatch.setattr(account, "finish_at_sign_in", finish)
    monkeypatch.setattr(account, "finish_one", finish_one)
    monkeypatch.setattr(account, "let_go", counted_let_go)
    monkeypatch.setattr(db, "new_session", session)

    async def run():
        task = asyncio.create_task(web.sign_in_claim(uid))
        until = time.monotonic() + 10
        while not entered.is_set() and time.monotonic() < until:
            await asyncio.sleep(0.01)
        if not entered.is_set():
            return
        task.cancel()  # a native cancel: the await on the worker returns at once, the worker runs on
        try:
            await task
        except asyncio.CancelledError:
            cancelled.append(True)
        pressed.append(account.take_hold(uid))  # a Delete press's hold, as press_hold takes it
        pressed.append(account.mark_delete(uid))  # and its mark
        release.set()
        until = time.monotonic() + 10
        while not done.is_set() and time.monotonic() < until:
            await asyncio.sleep(0.01)

    try:
        asyncio.run(run())
    finally:
        release.set()
        held = account.deleting_now(uid)
        real_let_go(uid)
    assert held  # the press's hold is still the press's
    assert entered.is_set() and cancelled == [True] and done.is_set() and waited == [True]
    assert pressed[0] is True and pressed[1].get("marked") is True
    assert reads == [] and finished == [] and answers == [account.BUSY]
    with db.session_scope() as s:
        assert s.get(User, uid) is not None  # not deleted under the press
    assert let_go == [uid]  # the web's, once


def test_a_web_sign_in_lets_its_claim_go_once_a_guard(client, monkeypatch):
    """Guard, D27 with D2: a web sign-in's claim, handed to its worker and taken over there, is let go exactly once,
    by the worker: the web lets go only a claim it took back."""
    sign_in(client)
    uid = only_user().id
    client.cookies.clear()
    real_let_go, let_go = account.let_go, []

    def counted_let_go(user_id):
        let_go.append(user_id)
        return real_let_go(user_id)

    monkeypatch.setattr(account, "let_go", counted_let_go)
    r = sign_in(client)
    assert r.status_code == 303 and session_of(client)[web.USER] == uid
    assert let_go == [uid]
    assert uid not in account._running and uid not in account._signing_in


def test_a_worker_failing_after_it_took_the_claim_over_lets_it_go_once_a_guard(client, monkeypatch):
    """Guard, D27 with D2: a failure inside the worker after it took the claim over (its read under the claim) lets the
    claim go exactly once, by the worker, and the account's hold is free after."""
    sign_in(client)
    uid = only_user().id
    client.cookies.clear()
    real_finish, real_session, real_let_go = account.finish_at_sign_in, db.new_session, account.let_go
    inside, let_go = threading.local(), []

    def finish(user_id):
        inside.on = True
        try:
            return real_finish(user_id)
        finally:
            inside.on = False

    def session(*args, **kwargs):
        if getattr(inside, "on", False):
            raise RuntimeError("the read under the claim failed")
        return real_session(*args, **kwargs)

    def counted_let_go(user_id):
        let_go.append(user_id)
        return real_let_go(user_id)

    monkeypatch.setattr(account, "finish_at_sign_in", finish)
    monkeypatch.setattr(db, "new_session", session)
    monkeypatch.setattr(account, "let_go", counted_let_go)
    with pytest.raises(RuntimeError, match="the read under the claim failed"):
        sign_in(client)
    assert let_go == [uid]
    assert uid not in account._running and uid not in account._signing_in
    assert account.take_hold(uid, sign_in=True) is True  # the hold is free
    real_let_go(uid)


def test_a_sign_in_meeting_a_delete_s_hold_runs_no_worker_a_guard(client, monkeypatch):
    """Guard, D27 with D2: a sign-in that meets a delete's hold is told Being deleted and its worker never runs: the
    function the worker would run is never called, and the delete's hold stays the delete's."""
    sign_in(client)
    uid = only_user().id
    client.cookies.clear()
    ran = []
    monkeypatch.setattr(account, "finish_at_sign_in", lambda user_id: ran.append(user_id) or account.HELD)
    with account.deleting(uid) as first:
        assert first is True
        r = sign_in(client)
        assert account.deleting_now(uid)
    assert r.status_code == 409 and "Being deleted" in r.text and session_of(client) == {}
    assert ran == []
