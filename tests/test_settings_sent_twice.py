"""Stage 11, B5: the four settings writes on the switched stores (what the assistant may do, where a delete is confirmed,
Stop sending to my assistant, the two note choices) keep their change and their answer in one commit, as every other
write there does. Stop keeping my health data and Delete my account stay on the older guard, on purpose. Synthetic data;
no network. Two sends at the same moment take one lock after the other here, and meet on PostgreSQL."""

import contextvars
import re
import threading

import pytest
from sqlalchemy import event, select

from app import db, services, web, web_auth
from app.models import User, WriteKey
from app.services import account as account_checks, common, consent, memory, weight
from app.weight_store import receipts
from tests.test_mcp import every_table
from tests.test_pieces_areas import switched  # noqa: F401 - fixture: every store switched, built once a run
from tests.test_rebirth_memory import call, ok, site  # noqa: F401 - fixture
from tests.test_web import post, seam, session_of, web_client  # noqa: F401 - fixtures

# name -> (its address, its fields, how the change reads back, before, after, the page it lands on, where it is written)
WRITES = {
    "set_claude_can": ("/settings/claude-can", {"claude_can": "log"}, lambda uid: user_of(uid).claude_can,
                       "log_delete", "log", (services.set_claude_can, "log")),
    "set_delete_in_chat": ("/settings/delete-confirm", {"delete_in_chat": "chat"},
                           lambda uid: user_of(uid).delete_in_chat, False, True, (services.set_delete_in_chat, "chat")),
    "stop_assistant": ("/settings/stop-assistant", {}, lambda uid: consent.state(uid)["assistant"] is None,
                       False, True, (consent.take_back, "assistant")),
    "memory_choices": ("/settings/context", {"action": "choices", "revision": "0"},  # on by the boxes until the person chooses
                       lambda uid: choices_of(uid), (True, True, 0), (False, False, 1), None),
}
KEY = "a-form-key-0001"


@pytest.fixture(autouse=True)
def no_account_is_deleted_at_the_provider(monkeypatch):
    async def deleted(subject):
        return None

    monkeypatch.setattr(web_auth, "delete_identity", deleted)


def user_of(uid):
    with db.new_session() as s:
        return s.get(User, uid)


def choices_of(uid):
    with db.new_session() as s:
        held = memory.choices(s, uid)
    return held["keep"], held["share"], held["revision"]


def kept(uid):
    with db.new_session() as s:
        return s.execute(select(receipts).where(receipts.c.user_id == uid)).all()


def change(uid, **fields):
    with db.session_scope() as s:
        for name, value in fields.items():
            setattr(s.get(User, uid), name, value)


def everything():
    """Every row but the call log's, the kept answers' too."""
    with db.new_session() as s:
        return every_table(), sorted(map(str, s.execute(select(receipts)).all()))


@pytest.mark.parametrize("name", WRITES)
def test_the_same_form_sent_twice_changes_once_and_lands_in_one_place(site, name):
    client, _, uid, _ = site
    path, fields, now, before, after, _ = WRITES[name]
    assert now(uid) == before
    first = post(client, path, key=KEY, **fields)
    assert first.status_code == 303 and "saved=" in first.headers["location"] and now(uid) == after
    held = everything()
    second = post(client, path, key=KEY, **fields)
    assert second.status_code == 303 and everything() == held
    if name == "stop_assistant":  # its page reads first and finds nothing left to take back
        assert "saved=unchanged" in second.headers["location"]
    else:
        assert second.headers["location"] == first.headers["location"]
    with db.new_session() as s:
        assert not s.scalars(select(WriteKey)).all()  # one guard: no row of the older one
    [mine] = kept(uid)
    assert mine.operation == name and mine.answer


@pytest.mark.parametrize("name", WRITES)
def test_an_old_form_sent_again_never_undoes_a_later_choice(site, name):
    client, _, uid, _ = site
    path, fields, now, before, after, _ = WRITES[name]
    assert post(client, path, key=KEY, **fields).status_code == 303 and now(uid) == after
    if name == "stop_assistant":
        consent.agree(uid, ["assistant"])
    elif name == "memory_choices":
        ok(memory.set_choices(uid, keep=True, share=True, revision=1))
    else:
        back = {"set_claude_can": "log_delete", "set_delete_in_chat": "page"}[name]
        ok(getattr(services, name)(uid, back))
    later = now(uid)
    assert later != after
    again = post(client, path, key=KEY, **fields)
    assert now(uid) == later and "saved=" not in again.headers.get("location", "")


@pytest.mark.parametrize("name", WRITES)
def test_a_stop_between_the_change_and_the_answer_leaves_neither(site, name):
    client, _, uid, _ = site
    path, fields, now, before, after, _ = WRITES[name]
    engine, stopped = db.get_engine(), []

    def stop(conn, cursor, statement, parameters, context, many):
        if re.match(rf"\s*(INSERT INTO {receipts.name}|UPDATE {WriteKey.__tablename__})\b", statement):
            stopped.append(statement)
            raise RuntimeError("the process stopped here")

    event.listen(engine, "before_cursor_execute", stop)
    try:
        try:
            post(client, path, key=KEY, **fields)
        except RuntimeError:  # the test client hands on what the app raised
            pass
    finally:
        event.remove(engine, "before_cursor_execute", stop)
    assert stopped and now(uid) == before and not kept(uid)
    assert post(client, path, key=KEY, **fields).status_code == 303 and now(uid) == after


@pytest.mark.parametrize("name", WRITES)
def test_a_kept_answer_of_before_the_change_is_emptied_with_it(site, name):
    client, token, uid, _ = site
    path, fields, now, _, after, _ = WRITES[name]
    ok(call(client, token, "log", kind="bodyweight", details={"kg": 80}, key="an-assistant-key-01"))
    [mine] = kept(uid)
    assert mine.answer
    assert post(client, path, key=KEY, **fields).status_code == 303 and now(uid) == after
    held = {row.operation: row.answer for row in kept(uid)}
    assert held["log"] is None and held[name]


@pytest.mark.parametrize("name", WRITES)
def test_each_still_works_when_the_write_limit_is_reached(site, name, monkeypatch):
    client, _, uid, _ = site
    path, fields, now, _, after, _ = WRITES[name]
    monkeypatch.setattr(common, "WRITE_LIMIT", 3)
    day = db.utcnow().date().isoformat()
    codes = [post(client, f"/day/{day}/weigh-in", key=f"a-weigh-in-key-{n}", kg=str(80 + n / 10)).status_code
             for n in range(5)]
    assert codes[-1] == 429 and 303 in codes
    assert post(client, path, key=KEY, **fields).status_code == 303 and now(uid) == after


@pytest.mark.parametrize("state", ["suspended", "no health yes"])
@pytest.mark.parametrize("name", WRITES)
def test_a_suspended_person_and_one_with_no_health_yes_can_stop_their_assistant_and_change_nothing_else(
        site, name, state):
    client, _, uid, _ = site
    path, fields, now, before, after, _ = WRITES[name]
    if state == "suspended":
        change(uid, status="suspended")
    else:
        assert consent.take_back(uid, "health")["changed"]
    stood = now(uid)  # notes the person never chose on go off with the health box
    assert (stood == before) is ((name, state) != ("memory_choices", "no health yes"))
    r = post(client, path, key=KEY, **fields)
    if name == "stop_assistant":
        assert r.status_code == 303 and "saved=stop_assistant" in r.headers["location"] and now(uid) == after
        [mine] = kept(uid)
        assert mine.answer
    elif state == "suspended":
        assert r.status_code == 403 and "suspended" in r.text and now(uid) == stood
    else:
        assert r.status_code == 303 and r.headers["location"].endswith("/consent") and now(uid) == stood


def test_two_presses_past_the_page_s_own_read_change_once_and_answer_the_same(site):
    """Stop sending to my assistant reads the choices before it writes. Two presses that both read them first meet in
    the write itself, each in a thread of its own. It goes last: until they are made, the note choices
    go by the assistant's box."""
    _, _, uid, _ = site

    def choose_notes(user_id, both):
        return memory.set_choices(user_id, keep=both, share=both, revision=0)

    pressed = {name: WRITES[name][5] for name in ("set_claude_can", "set_delete_in_chat")}
    pressed |= {"memory_choices": (choose_notes, False), "stop_assistant": WRITES["stop_assistant"][5]}
    assert pressed.keys() == WRITES.keys()
    for name, (service, value) in pressed.items():
        _, _, now, _, after, _ = WRITES[name]
        start, answers, faults = threading.Barrier(2), [], []

        def press():
            web._FORM_KEY.set(KEY)
            web._NEEDS.set(common.Needs(False, True, consent.BOXES[:1]))
            start.wait()
            try:
                answers.append(web.logged_write(uid, name, service, uid, value))
            except BaseException as exc:  # noqa: BLE001 - told by the assertion below
                faults.append(exc)

        threads = [threading.Thread(target=contextvars.copy_context().run, args=(press,)) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        assert not faults and len(answers) == 2 and answers[0] == answers[1], (name, faults, answers)
        assert now(uid) == after and [r.operation for r in kept(uid) if r.answer] == [name]


def test_a_gate_asked_under_the_lock_still_refuses_a_change_made_since(site):
    """The write relies on its page's own gate, asked again under the lock: a suspension that lands between the two
    refuses what the gate refuses, and nothing is written."""
    _, _, uid, _ = site
    change(uid, status="suspended")
    for needs, refused in ((common.Needs(True, True, consent.BOXES[:2]), True),
                           (common.Needs(False, True, consent.BOXES[:1]), False), (None, True)):
        def press():
            web._NEEDS.set(needs)
            return web.logged_write(uid, "set_delete_in_chat", services.set_delete_in_chat, uid, "chat")

        change(uid, delete_in_chat=False)
        out = contextvars.copy_context().run(press)
        assert ("error" in out) == refused and user_of(uid).delete_in_chat is not refused, needs


def test_stop_keeping_my_health_data_turns_logging_off_even_when_the_erase_fails(site, monkeypatch):
    client, _, uid, _ = site
    used = []
    atomic = weight.atomic
    monkeypatch.setattr(weight, "atomic", lambda *a, **k: used.append(a[1]) or atomic(*a, **k))

    def fails(user_id):
        raise RuntimeError("the erase stopped")

    monkeypatch.setattr(account_checks, "purge", fails)
    r = post(client, "/settings/stop-health", key=KEY)
    assert r.status_code == 500 and web.NOT_ERASED in r.text
    assert consent.state(uid)["health"] is None  # taken back in a commit of its own
    assert not used


def test_delete_my_account_leaves_no_row_and_no_kept_answer(site, monkeypatch):
    client, _, uid, _ = site
    used = []
    atomic = weight.atomic
    monkeypatch.setattr(weight, "atomic", lambda *a, **k: used.append(a[1]) or atomic(*a, **k))
    r = post(client, "/settings/delete", key=KEY)
    assert r.status_code == 200 and "Your account is deleted" in r.text
    assert user_of(uid) is None and not kept(uid) and not used
    assert not session_of(client).get(web.USER)
