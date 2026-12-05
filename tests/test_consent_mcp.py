"""The assistant's gate (contract consent-and-policy.md, K3: decisions 10 and 19).

An account is made only on Spotter's own page, with the person's yes. A call from a subject with no account, from an
account whose delete has started, or from an account without all three yeses at the current version answers
consent_required with the link to the choices page, on every function: no account made, nothing refreshed, no
userinfo lookup, and at most one bare call-log row a minute per subject. A suspended account meets the suspended
answer as before.

Each test starts with a token signed with seed=False or a row made with agreed=False, and asserts that starting state
first. The walk takes every function in mcp_server.NEEDS as it stands, by the dict, so it names none of them.
"""

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, update

from app import calllog, db, links, mcp_server, web_auth
from app.models import CallLog, ConsentEvent, User
from app.services import account, consent

from .conftest import claims, sign
from .test_mcp import REQUIRED, call, ok

# The refusal, typed here from the contract (decision 10 and K3's Refusal row), not read from the code.
LINK = "https://spotter.example.app/consent"
REFUSAL = {"error": "consent_required", "message": "Spotter needs the person's choices first.",
           "fix": "Before Spotter can be used here, the person signs in and makes their choices on this page: "
                  f"{LINK}. Give them the link."}
NAMES = list(mcp_server.NEEDS)  # every function, the owner's included, by the dict
SUBJECT = "user_01CONSENT"
OLD = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)  # a last_seen_at and updated_at long past


@pytest.fixture
def now(monkeypatch) -> list[float]:
    """The memos' clock, held still: a test moves it by hand."""
    held = [1000.0]
    monkeypatch.setattr(mcp_server, "clock", lambda: held[0])
    return held


@pytest.fixture
def swept(monkeypatch):
    """The clean-up's daily group is not due, so no call here finishes a marked account."""
    monkeypatch.setattr(calllog, "_swept", db.utcnow())
    monkeypatch.setattr(calllog, "_retry", None)


@pytest.fixture
def provider_delete(monkeypatch) -> list[str]:
    """The provider's delete, recorded: no test here reaches the outside world."""
    sent: list[str] = []

    async def fake(subject):
        sent.append(subject)

    monkeypatch.setattr(web_auth, "delete_identity", fake)
    return sent


def users() -> list[User]:
    with db.session_scope() as s:
        return list(s.scalars(select(User).order_by(User.id)))


def row_of(subject: str) -> User | None:
    with db.session_scope() as s:
        return s.scalar(select(User).where(User.subject == subject))


def consent_rows() -> int:
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(ConsentEvent))


def call_rows() -> list[CallLog]:
    with db.session_scope() as s:
        return list(s.scalars(select(CallLog).order_by(CallLog.id)))


def token_for(subject: str = SUBJECT, **more) -> str:
    """A token that seeds nothing: the starting state is the test's own."""
    return sign(claims(sub=subject, **more), seed=False)


def refused(client, token: str, name: str, arguments: dict | None = None) -> None:
    """One call, answered with the refusal word for word, as structure and as text."""
    result = call(client, token, name, REQUIRED.get(name, {}) if arguments is None else arguments)
    assert result["isError"] is True, (name, result)
    assert result["structuredContent"] == REFUSAL, name
    assert json.loads(result["content"][0]["text"]) == REFUSAL, name


def walk(client, token: str) -> None:
    for name in NAMES:
        refused(client, token, name)


def assert_bare(row: CallLog, function: str) -> None:
    """A refused call's row: the function, the time and the refusal only (decision 19)."""
    assert (row.function, row.ok, row.error_code, row.outcome, row.step) == (
        function, False, "consent_required", "refused", "account")
    assert (row.user_id, row.tried, row.caller, row.request_id, row.notes, row.frame) == (None,) * 6
    assert (row.ms, row.result_bytes) == (0, 0) and row.started_at is not None


@pytest.fixture
def make_legacy(make_user):
    """make_legacy(subject, **fields): an account with no yes, as every account from before this release, with a
    stale last_seen_at and updated_at. It asserts that starting state."""

    def make(subject: str = SUBJECT, **fields) -> User:
        user = make_user(subject=subject, agreed=False, last_seen_at=OLD, updated_at=OLD, **fields)
        assert consent.state(user.id) == {"terms": None, "health": None, "assistant": None}  # it starts with no yes
        return user
    return make


# ---------------------------------------------------------------- no account

def test_the_link_is_the_choices_page():
    assert links.page("consent") == LINK and mcp_server.consent_required() == REFUSAL


def test_a_subject_with_no_account_is_refused_on_every_function_and_nothing_is_made(make_client, provider, now):
    client = make_client()
    assert users() == [] and consent_rows() == 0 and call_rows() == []  # it starts with no account at all
    walk(client, token_for())
    assert users() == [] and consent_rows() == 0  # no account, no yes
    assert provider.count("/oauth2/userinfo") == 0
    [row] = call_rows()  # one bare row: the memo holds back the rest of the minute
    assert_bare(row, NAMES[0])


def test_the_owner_s_own_subject_with_no_account_is_refused_too(make_client, now):
    owner = "user_01OWNERNEW"
    client = make_client(owner_user_id=owner)
    assert row_of(owner) is None  # it starts with no row
    walk(client, token_for(owner))
    assert users() == []


def test_a_call_that_does_not_fit_gets_the_refusal_not_the_schema_s_words(make_client, make_user, now):
    client = make_client()
    assert row_of(SUBJECT) is None  # it starts with no row
    for name in NAMES:
        refused(client, token_for(), name, {"not_a_field": 1})
    assert users() == []
    make_user(subject="user_01AGREED")  # the same misfit from an agreed account meets the schema's words
    other = call(client, token_for("user_01AGREED"), "whoami", {"not_a_field": 1})["structuredContent"]
    assert other["error"] == "invalid_field"


# ---------------------------------------------------------------- an account without all three yeses

def take_back_assistant(user: User) -> None:
    assert consent.take_back(user.id, "assistant")["changed"] == ["assistant"]


def agree_two(user: User) -> None:
    assert consent.agree(user.id, ["terms", "health"])["changed"] == ["terms", "health"]


STATES = {
    "no yes": None,
    "box 3 missing": agree_two,
    "box 3 taken back": lambda user: (consent.agree(user.id, consent.BOXES), take_back_assistant(user)),
}


@pytest.mark.parametrize("state", list(STATES))
def test_an_account_without_all_three_yeses_is_refused_and_left_as_it_is(make_client, make_legacy, provider, now,
                                                                        state):
    client = make_client()
    user = make_legacy()
    if STATES[state] is not None:
        STATES[state](user)
    given = consent.state(user.id)
    assert given["assistant"] is None and consent.can_share(user.id) is False  # it starts without box 3
    assert (given["terms"] is not None, given["health"] is not None) == {
        "no yes": (False, False), "box 3 missing": (True, True), "box 3 taken back": (True, True)}[state]
    events = consent_rows()
    walk(client, token_for(email="new@example.com", name="New Name"))
    after = row_of(SUBJECT)
    # Nothing refreshed: not the email or name the token carries, not last_seen_at, not updated_at; no lookup.
    assert (after.email, after.name, after.last_seen_at, after.updated_at) == (None, None, OLD, OLD)
    assert provider.count("/oauth2/userinfo") == 0
    assert consent_rows() == events and len(users()) == 1
    [row] = call_rows()
    assert_bare(row, NAMES[0])


def test_a_yes_on_an_older_version_is_refused(make_client, make_user, monkeypatch, now):
    client = make_client()
    user = make_user(subject=SUBJECT)
    assert consent.can_share(user.id) is True  # it starts agreed at today's version
    whoami = ok(client, token_for(), "whoami")
    assert whoami["account_id"] == user.id
    monkeypatch.setattr(consent, "ASK_AGAIN_BEFORE", consent.POLICY_DATE + timedelta(days=1))  # the pages changed
    assert consent.can_share(user.id) is False
    walk(client, token_for())


def test_the_normal_whoami_once_the_three_yeses_are_given(make_client, make_legacy, provider, now):
    client = make_client()
    provider.userinfo = {"sub": SUBJECT, "email": "asha@example.com", "name": "Asha Test"}
    user = make_legacy()
    token = token_for()
    refused(client, token, "whoami")
    assert consent.agree(user.id, consent.BOXES)["changed"] == list(consent.BOXES)
    who = ok(client, token, "whoami")
    assert who["account_id"] == user.id and who["user_id"] == SUBJECT
    # An agreed account keeps the refresh and the userinfo lookup.
    after = row_of(SUBJECT)
    assert provider.count("/oauth2/userinfo") == 1
    assert (after.email, after.name) == ("asha@example.com", "Asha Test") and after.last_seen_at > OLD
    rows = call_rows()
    assert len(rows) == 2 and rows[1].user_id == user.id and rows[1].error_code is None


# ---------------------------------------------------------------- being deleted, deleted, suspended

def test_an_account_being_deleted_is_refused_and_its_delete_is_left_to_the_retry(make_client, make_user, swept,
                                                                                provider_delete, now):
    client = make_client()
    user = make_user(subject=SUBJECT)
    assert account.mark_delete(user.id)["marked"] is True
    assert row_of(SUBJECT).delete_started_at is not None and consent.can_share(user.id)  # it starts marked, agreed
    walk(client, token_for())
    assert row_of(SUBJECT).delete_started_at is not None  # still there, still marked
    assert provider_delete == []
    [row] = call_rows()
    assert_bare(row, NAMES[0])


def test_an_old_token_after_a_delete_finds_no_account_and_makes_none(make_client, make_user, now):
    client = make_client()
    user = make_user(subject=SUBJECT)
    token = token_for()
    assert ok(client, token, "whoami")["account_id"] == user.id  # it starts as a working account
    assert account.delete_account(user.id)["deleted"] is True
    assert users() == []
    walk(client, token)
    assert users() == [] and consent_rows() == 0


def suspend(user: User) -> None:
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == user.id).values(status=mcp_server.SUSPENDED))


@pytest.mark.parametrize("agreed", [True, False], ids=["agreed", "no yes"])
def test_a_suspended_account_meets_the_suspended_answer_as_before(make_client, make_user, agreed, now):
    client = make_client()
    user = make_user(subject=SUBJECT, agreed=agreed)
    suspend(user)
    assert row_of(SUBJECT).status == "suspended" and consent.can_share(user.id) is agreed  # its starting state
    token = token_for()
    for name in NAMES:
        result = call(client, token, name, REQUIRED.get(name, {}))
        assert result["isError"] is True, name
        assert result["structuredContent"] == mcp_server.ACCOUNT_SUSPENDED, name
    rows = call_rows()  # each call its own row, with the account on it, as before
    assert [r.function for r in rows] == NAMES
    for row in rows:
        assert (row.user_id, row.error_code, row.step) == (user.id, "account_suspended", "account"), row.function


def test_a_suspension_lifted_during_the_call_still_meets_the_suspended_answer(make_client, make_user, monkeypatch,
                                                                             now):
    """The gate let a suspended account with no yes through for the suspended answer; the owner lifts the suspension
    while the row is refreshed. The call still meets the suspended answer: the work never runs without the yeses."""
    client = make_client()
    user = make_user(subject=SUBJECT, agreed=False)
    suspend(user)
    assert consent.can_share(user.id) is False  # its starting state: suspended, no yes
    real = mcp_server.users.refresh_user

    def lifted_meanwhile(*args, **kwargs):
        with db.session_scope() as s:
            s.execute(update(User).where(User.id == user.id).values(status="active"))
        return real(*args, **kwargs)

    monkeypatch.setattr(mcp_server.users, "refresh_user", lifted_meanwhile)
    result = call(client, token_for(), "whoami")
    assert result["isError"] is True and result["structuredContent"] == mcp_server.ACCOUNT_SUSPENDED
    assert row_of(SUBJECT).status == "active"  # lifted, as the owner did
    [row] = call_rows()
    assert (row.user_id, row.error_code) == (user.id, "account_suspended")


def test_a_suspended_account_being_deleted_is_refused_by_the_gate_first(make_client, make_user, swept,
                                                                       provider_delete, now):
    client = make_client()
    user = make_user(subject=SUBJECT)
    suspend(user)
    assert account.mark_delete(user.id)["marked"] is True
    assert row_of(SUBJECT).status == "suspended" and row_of(SUBJECT).delete_started_at is not None
    refused(client, token_for(), "whoami")
    [row] = call_rows()
    assert_bare(row, "whoami")


# ---------------------------------------------------------------- the bare row, one a minute per subject

def test_one_bare_row_a_minute_per_subject(make_client, now):
    client = make_client()
    assert users() == []  # it starts with no account
    a, b = token_for("user_01A"), token_for("user_01B")
    refused(client, a, "whoami")
    refused(client, a, "get_log")
    assert len(call_rows()) == 1
    refused(client, b, "get_log")  # another subject in the same minute: a row of its own
    assert [r.function for r in call_rows()] == ["whoami", "get_log"]
    now[0] += mcp_server.REFUSED_ROW_EVERY - 1
    refused(client, a, "list_exercises")
    assert len(call_rows()) == 2
    now[0] += 1  # a minute after the first
    refused(client, a, "list_exercises")
    rows = call_rows()
    assert [r.function for r in rows] == ["whoami", "get_log", "list_exercises"]
    for row, function in zip(rows, ["whoami", "get_log", "list_exercises"]):
        assert_bare(row, function)
    assert mcp_server.REFUSED_ROW_EVERY == 60


def test_each_built_app_has_its_own_minute(make_client, now):
    first, second = make_client(), make_client()
    assert users() == []  # it starts with no account
    refused(first, token_for(), "whoami")
    refused(second, token_for(), "whoami")  # no test leans on another app's memo
    assert len(call_rows()) == 2


def test_the_refusal_is_read_and_written_off_the_event_loop(make_client, make_legacy, monkeypatch, now):
    client = make_client()
    make_legacy()
    seen: list[bool] = []
    real_session, real_refused = db.new_session, calllog.refused_row

    def on_loop() -> bool:
        try:
            asyncio.get_running_loop()
            return True
        except RuntimeError:
            return False

    def session():
        seen.append(on_loop())
        return real_session()

    def refused_row(*args):
        seen.append(on_loop())
        return real_refused(*args)

    monkeypatch.setattr(db, "new_session", session)
    monkeypatch.setattr(calllog, "refused_row", refused_row)
    refused(client, token_for(), "whoami")
    assert len(seen) >= 3 and not any(seen)  # the find, the yeses and the row, each in a worker thread


def test_a_refused_call_meets_no_later_step(make_client, monkeypatch, now):
    """The order: the gate before the row's start, the switch, the owner check and the read limit."""
    client = make_client()
    assert users() == []  # it starts with no account
    touched: list[str] = []
    for name in ("start", "finish"):
        real = getattr(calllog, name)
        monkeypatch.setattr(calllog, name, lambda *a, _n=name, _r=real, **k: touched.append(_n) or _r(*a, **k))
    monkeypatch.setattr(mcp_server, "check_reads", lambda *a: touched.append("check_reads"))
    monkeypatch.setattr(mcp_server, "not_allowed", lambda *a: touched.append("not_allowed"))
    walk(client, token_for())
    assert touched == []
    [row] = call_rows()
    assert_bare(row, NAMES[0])
