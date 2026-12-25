"""The close command: python -m app.close_account <account number> (contract consent-and-policy.md, decisions 14
and 24). Run here in-process, on the test database, never as a subprocess: a subprocess would read the real
environment.
"""

import pytest
from sqlalchemy import func, select

from app import calllog, close_account, config, db, services, web_auth
from app.models import OwnerAction, User
from tests.live import Bodyweight

from .conftest import settings

OWNER = "user_01OWNER"
EMAIL, NAME = "close.me@example.com", "Close Me Person"
SECRET = "password=hunter2 at db.internal"


@pytest.fixture(autouse=True)
def _daily_group_swept(monkeypatch):
    """The daily group is not due: no write in a test finishes a marked account by itself."""
    monkeypatch.setattr(calllog, "_swept", db.utcnow())
    monkeypatch.setattr(calllog, "_retry", None)


@pytest.fixture
def provider_delete(monkeypatch):
    """The seam's delete_identity, recorded. `fail` makes it raise that exception."""
    state = {"subjects": [], "fail": None}

    async def fake(subject):
        state["subjects"].append(subject)
        if state["fail"] is not None:
            raise state["fail"]

    monkeypatch.setattr(web_auth, "delete_identity", fake)
    return state


@pytest.fixture
def person(make_user):
    user = make_user(email=EMAIL, name=NAME)
    for kg in ("80", "81"):
        assert "error" not in services.log_bodyweight(user.id, {"kg": kg, "allow_repeat": True}, "web")
    return user


def row_of(user_id: int) -> User | None:
    with db.session_scope() as s:
        return s.get(User, user_id)


def weigh_ins() -> int:
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(Bodyweight))


def run(capsys, *argv: str) -> tuple[int, str, str]:
    status = close_account.main(list(argv))
    out, err = capsys.readouterr()
    for text in (out, err):
        assert EMAIL not in text and NAME not in text and "hunter2" not in text
    return status, out, err


def confirmed(user_id: int) -> tuple[str, str, str]:
    """The close command's three words for this account: its number, --confirm and the code its look shows (13h)."""
    with db.session_scope() as s:
        return str(user_id), close_account.CONFIRM, close_account.confirm_code(s.get(User, user_id))


def test_it_closes_the_account_and_prints_the_number_and_the_counts(person, provider_delete, capsys):
    status, out, err = run(capsys, *confirmed(person.id))
    assert status == 0 and err == ""
    assert out.strip() == (f"Account {person.id} is closed. Rows deleted: user 1, weight_reading 2, "
                           "weight_revision 1, lift_session 0, bodyweight 0, "
                           "measurement 0, goal 0, saved_food 0, food_entry 0, cardio_entry 0, routine 0, program 0, "
                           "lift_set 0.")
    assert row_of(person.id) is None and weigh_ins() == 0
    assert provider_delete["subjects"] == [person.subject]


def test_it_marks_first_then_asks_the_provider(person, monkeypatch, capsys):
    seen = []

    async def fake(subject):
        seen.append(row_of(person.id).delete_started_at is not None)

    monkeypatch.setattr(web_auth, "delete_identity", fake)
    assert run(capsys, *confirmed(person.id))[0] == 0 and seen == [True]


def test_it_refuses_the_owner_s_own_account(make_user, provider_delete, capsys):
    config.use_settings(settings(owner_user_id=OWNER))
    owner = make_user(subject=OWNER, email=EMAIL, name=NAME)
    status, out, err = run(capsys, str(owner.id))
    assert status == 2 and out == "" and "the owner's own" in err
    assert row_of(owner.id).delete_started_at is None and provider_delete["subjects"] == []


def test_an_unknown_number_and_a_bad_argument_do_nothing(person, provider_delete, capsys):
    status, _, err = run(capsys, str(person.id + 999))
    assert status == 2 and f"no account has the number {person.id + 999}" in err
    for argv in ((), ("abc",), ("1", "2"), ("-1",), ("1.5",)):
        status, out, err = run(capsys, *argv)
        assert status == 2 and out == "" and err.strip() == close_account.USAGE, argv
    assert row_of(person.id).delete_started_at is None and provider_delete["subjects"] == []


@pytest.mark.parametrize("failure", [web_auth.DeleteFailed("ServerError"), RuntimeError(SECRET)],
                         ids=["delete failed", "any exception"])
def test_a_provider_failure_exits_1_with_the_mark_set_for_the_retry(person, provider_delete, capsys, failure):
    provider_delete["fail"] = failure
    status, out, err = run(capsys, *confirmed(person.id))
    assert status == 1 and out == "" and "stopped at the sign-in provider" in err
    assert row_of(person.id).delete_started_at is not None and weigh_ins() == 2
    provider_delete["fail"] = None  # the retry finishes it
    from app.services import account

    assert account.finish_deletes() == {"finished": [person.id], "left": []} and row_of(person.id) is None


def test_a_rows_failure_exits_1_with_the_mark_set(person, provider_delete, monkeypatch, capsys):
    from app.services import account

    def broken(user_id):
        raise RuntimeError(SECRET)

    monkeypatch.setattr(account, "delete_account", broken)
    status, out, err = run(capsys, *confirmed(person.id))
    assert status == 1 and out == "" and "stopped at its rows" in err
    assert row_of(person.id).delete_started_at is not None and weigh_ins() == 2


def test_a_fault_is_printed_by_its_type_and_frames_only(person, provider_delete, monkeypatch, capsys):
    from app.services import account

    def broken(user_id):
        raise RuntimeError(SECRET)

    monkeypatch.setattr(account, "mark_delete", broken)
    status, out, err = run(capsys, *confirmed(person.id))
    assert status == 1 and out == "" and err.startswith("FAILED: RuntimeError")
    assert provider_delete["subjects"] == []


def test_an_account_already_marked_is_finished(person, provider_delete, capsys):
    from app.services import account

    account.mark_delete(person.id)
    assert run(capsys, *confirmed(person.id))[0] == 0 and row_of(person.id) is None


def test_the_reason_on_the_owner_s_record_is_cleared_and_one_close_row_is_written(person, make_user,
                                                                                provider_delete, capsys):
    config.use_settings(settings(owner_user_id=OWNER))
    owner = make_user(subject=OWNER)
    services.set_account_status(owner, {"account_id": person.id, "action": "suspend", "reason": "Under 18"})
    assert run(capsys, *confirmed(person.id))[0] == 0
    with db.session_scope() as s:
        record = [(r.action, r.account_id, r.reason) for r in s.scalars(select(OwnerAction))]
    assert record == [("suspend", person.id, None), ("close", person.id, None)]
