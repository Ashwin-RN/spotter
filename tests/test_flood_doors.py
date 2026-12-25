"""Security part 2, package A: calls and floods at the two doors (docs/contracts/security-part-2.md, D1 to D4, D6,
D10, D13 to D15). The app's one Admission; the call slots on both doors and the routes that take none; the windows in
memory that count every call; the sparse refused rows; a suspended account's own window; the re-check under the lock
from each route's gates, walked over every POST route; the key row aged when its answer cannot be kept; the
resources' limit; no crash text; the three headers. No outside request: the provider's delete, the code exchange and
USDA are replaced here. A test that held before these rules says it is a guard."""

import asyncio
import json
import threading
import time

import pytest
from sqlalchemy import func, select, update
from starlette.applications import Starlette
from starlette.testclient import TestClient

from app import calllog, db, main, mcp_server, services, web, web_auth
from app.main import MAX_BODY_BYTES
from app.models import CallLog, ConsentEvent, User
from app.weight_store import Receipt
from tests.live import Bodyweight, revision_of
from app.services import common, consent, usda

from .conftest import HEADERS, claims, rpc, settings, sign
from .test_mcp import call, one_user
from .test_web import CONTACT, WEB, client, only_user, post, seam, sign_in, today_of, web_client  # noqa: F401

START_SWEEP = calllog.start_sweep  # the real starter: tests/conftest.py puts sweep in its place for every test
MCP = ("mcp", "user_01TEST")  # the default token's subject, as the MCP door keys its slots
WEB_SUBJECT = "user_01WEB"  # the subject the web seam signs in


@pytest.fixture(autouse=True)
def no_outside(monkeypatch):
    """No request leaves the test: the provider's delete, the code exchange (the web seam replaces it again) and
    USDA's urlopen."""
    async def deleted(subject):
        return None

    async def no_exchange(*args, **kwargs):
        raise AssertionError("an exchange reached the provider")

    def no_usda(*args, **kwargs):
        raise AssertionError("a request reached USDA")

    monkeypatch.setattr(web_auth, "delete_identity", deleted)
    monkeypatch.setattr(web_auth, "exchange", no_exchange)
    monkeypatch.setattr(usda, "urlopen", no_usda)


def weigh_ins() -> int:
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(Bodyweight))


def call_rows() -> int:
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(CallLog))


def key_rows() -> int:
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(Receipt))


def rows_of(function: str) -> list:
    with db.session_scope() as s:
        return list(s.execute(select(CallLog.outcome, CallLog.error_code).where(CallLog.function == function)
                              .order_by(CallLog.id)).all())


def fill(admission, key) -> None:
    for _ in range(admission.per[key[0]]):
        assert admission._try(key)


def empty(admission, key) -> None:
    for _ in range(admission.per[key[0]]):
        admission.free(key)


def weigh_in(client, token, kg: float = 80.5, **more):
    return call(client, token, "log", {"kind": "bodyweight", "details": {"kg": kg}, **more})


def set_user(uid: int, **values) -> None:
    with db.session_scope() as s:
        s.execute(update(User).where(User.id == uid).values(**values))


def at_row_start(monkeypatch, uid: int, change) -> None:
    """Between the door and the lock: the change lands as the call's row is started, after the gates and before the
    service takes the lock."""
    real = calllog.start

    def start(*args, **kwargs):
        change(uid)
        return real(*args, **kwargs)

    monkeypatch.setattr(calllog, "start", start)


def suspend(uid: int) -> None:
    set_user(uid, status="suspended")


def mark(uid: int) -> None:
    set_user(uid, delete_started_at=db.utcnow())


def wait_for_retry(client: TestClient) -> None:
    """Wait, through the app's own loop, for its start-up retry to end."""
    task = client.app.state.delete_retry

    async def done() -> None:
        await asyncio.wait_for(asyncio.shield(task), 10)

    client.portal.call(done)


# ---------------------------------------------------------------- D1: one object per app

def test_both_doors_run_their_work_with_the_app_s_one_admission(client, web_client, monkeypatch):
    seen = []
    real = services.log_bodyweight
    monkeypatch.setattr(services, "log_bodyweight", lambda *a, **k: seen.append(common.ADMISSION.get()) or real(*a, **k))
    sign_in(client)
    user = only_user()
    assert post(client, f"/day/{today_of(user).isoformat()}/weigh-in", kg="80").status_code == 303
    assert weigh_in(client, sign(claims(sub=WEB_SUBJECT)), kg=81)["isError"] is False
    assert seen == [client.app.state.admission] * 2
    assert web_client().app.state.admission is not client.app.state.admission  # one a built app, never shared


@pytest.mark.parametrize("arm", [{}, {"authkit_domain": None}], ids=["mcp set up", "mcp not set up"])
def test_the_start_up_retry_runs_with_the_app_s_admission(make_client, monkeypatch, arm):
    seen = []
    monkeypatch.setattr(main, "_finish_deletes_if_there", lambda stop: seen.append(common.ADMISSION.get()))
    client = make_client(**arm)
    wait_for_retry(client)
    assert seen == [client.app.state.admission]


def test_the_clean_up_runs_with_the_app_s_admission(http, monkeypatch):
    monkeypatch.setattr(calllog, "start_sweep", START_SWEEP)
    monkeypatch.setattr(calllog, "_swept", None)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    seen, done = [], threading.Event()
    real = calllog._sweep_beside

    def beside():
        seen.append(common.ADMISSION.get())
        try:
            real()
        finally:
            done.set()

    monkeypatch.setattr(calllog, "_sweep_beside", beside)
    assert call(http, sign(), "whoami")["isError"] is False
    assert done.wait(10)
    assert seen == [http.app.state.admission]


def test_the_clean_up_a_call_starts_carries_nothing_of_that_call(http, monkeypatch):
    """D1, D6: a call of an account marked for delete while it ran (its re-check refuses), finishing as the daily group
    falls due, starts the clean-up in a context of its own: only the app's Admission goes with it, never the call's
    needs or request id. So the clean-up finishes that very account, rows and all. The key claim is a guard: it was
    never in the context by the time the row is finished."""
    token = sign()
    weigh_in(http, token)
    user = one_user()
    at_row_start(monkeypatch, user.id, mark)
    monkeypatch.setattr(calllog, "start_sweep", START_SWEEP)
    monkeypatch.setattr(calllog, "_swept", None)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    seen, done = [], threading.Event()
    real = calllog._sweep_beside

    def beside():
        seen.append((common.CALL.get(), common._CLAIM.get(), calllog.REQUEST_ID.get(), common.ADMISSION.get()))
        try:
            real()
        finally:
            done.set()

    monkeypatch.setattr(calllog, "_sweep_beside", beside)
    result = weigh_in(http, token, kg=81)
    assert done.wait(10)  # first: the clean-up ends before the test can, so it never meets the real provider
    assert result["isError"] is True and result["structuredContent"]["error"] == "consent_required"
    with db.session_scope() as s:
        assert s.get(User, user.id) is None and s.scalar(select(func.count()).select_from(Bodyweight)) == 0
    admission = http.app.state.admission
    assert admission.deleted_at(user.subject, web.HELD_SECONDS) is not None  # D16: the Admission went with it
    assert seen == [(None, None, None, admission)]


def test_a_door_built_with_no_admission_raises(app_settings):
    from app.auth import JwksTokenVerifier, UserinfoClient

    wrapper = mcp_server.Wrapper(UserinfoClient(app_settings))
    with pytest.raises(LookupError):
        asyncio.run(wrapper.call("whoami", mcp_server.WhoamiResult, lambda account: {}))
    server = mcp_server.build_server(app_settings, JwksTokenVerifier(app_settings), UserinfoClient(app_settings))
    with pytest.raises(LookupError):
        asyncio.run(server.call_tool("whoami", {}))
    bare = Starlette(routes=web.routes(settings(**WEB)))
    with TestClient(bare, raise_server_exceptions=True) as plain, pytest.raises(LookupError):
        plain.get("/")


def test_a_direct_service_call_runs_with_no_admission(make_user, monkeypatch):
    """A direct call (a test, the close command) has no window in memory and nothing checked again."""
    user = make_user()
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)
    assert common.ADMISSION.get() is None and common.CALL.get() is None
    assert "error" not in services.log_bodyweight(user.id, {"kg": 80}, "claude")
    assert "error" not in services.log_bodyweight(user.id, {"kg": 81}, "claude")  # one more, as before (the notes)


# ---------------------------------------------------------------- D2: calls in flight

def test_the_app_s_slots_are_pool_and_overflow_less_the_exports_and_the_kept_back(make_client):
    client = make_client(db_pool_size=5, db_max_overflow=5)
    admission = client.app.state.admission
    assert admission.ceiling == 5 + 5 - web.EXPORTS_AT_ONCE - common.RESERVED_SLOTS == 6
    assert admission.per == {"mcp": common.MCP_SLOTS, "web": common.WEB_SLOTS} == {"mcp": 4, "web": 1}
    assert admission.wait == db.POOL_TIMEOUT
    assert common.app_slots(1, 0, 2) == 1  # never fewer than 1


def test_one_person_s_two_kinds_of_slot_are_fewer_than_the_app_s(app_settings):
    slots = common.app_slots(app_settings.db_pool_size, app_settings.db_max_overflow, web.EXPORTS_AT_ONCE)
    assert common.MCP_SLOTS + common.WEB_SLOTS < slots


@pytest.mark.parametrize("app, cut", [(6, (4, 1, True)), (5, (3, 1, True)), (4, (2, 1, True)), (3, (1, 1, True)),
                                      (2, (1, 1, False)), (1, (1, 1, False))])
def test_a_small_pool_cuts_a_person_s_slots_never_below_1_a_door(app, cut):
    assert common.person_slots(app) == cut


@pytest.mark.parametrize("pool, overflow, per, warned", [(5, 5, {"mcp": 4, "web": 1}, False),
                                                         (4, 3, {"mcp": 1, "web": 1}, False),
                                                         (3, 3, {"mcp": 1, "web": 1}, True)])
def test_the_app_takes_the_cut_and_the_start_says_when_it_cannot_be_kept(make_client, logs, pool, overflow, per,
                                                                          warned):
    client = make_client(db_pool_size=pool, db_max_overflow=overflow)
    assert client.app.state.admission.per == per
    said = [r.getMessage() for r in logs.records if r.getMessage().startswith("Call slots: the app has")]
    assert bool(said) is warned


def test_the_mcp_slot_is_keyed_on_the_subject_and_taken_before_the_schema_check_and_the_gate(http, monkeypatch):
    token = sign()
    weigh_in(http, token)
    admission = http.app.state.admission
    fill(admission, MCP)
    monkeypatch.setattr(admission, "wait", 0.2)

    def no_gate(subject):
        raise AssertionError("the gate ran without a slot")

    def no_schema(*args):
        raise AssertionError("the schema was checked without a slot")

    monkeypatch.setattr(mcp_server, "gate", no_gate)
    monkeypatch.setattr(mcp_server, "misfit", no_schema)
    rows, before = call_rows(), weigh_ins()
    for arguments in ({"kind": "bodyweight", "details": {"kg": 80.5}}, {"kind": "bodyweight", "nope": 1}):
        result = call(http, token, "log", arguments)
        assert result["isError"] is True and result["structuredContent"]["error"] == "database_unavailable"
    assert call_rows() == rows and weigh_ins() == before  # a slot refusal writes no row
    assert admission.refusals["mcp"] == 2
    empty(admission, MCP)


def test_a_slot_refusal_logs_one_warning_a_minute(http, monkeypatch, logs):
    token = sign()
    admission = http.app.state.admission
    now = [1000.0]
    monkeypatch.setattr(common, "admission_clock", lambda: now[0])
    monkeypatch.setattr(admission, "wait", 0)
    fill(admission, MCP)
    for _ in range(3):
        weigh_in(http, token)
    now[0] += 60
    weigh_in(http, token)
    lines = [r.getMessage() for r in logs.records if "Call slots full" in r.getMessage()]
    assert lines == ["Call slots full: 1 refused on mcp since start", "Call slots full: 4 refused on mcp since start"]
    empty(admission, MCP)


def test_another_person_is_not_held_up_by_one_person_s_full_slots(http, monkeypatch):
    token = sign()
    weigh_in(http, token)
    admission, uid = http.app.state.admission, one_user().id
    fill(admission, MCP)
    fill(admission, ("web", uid))
    monkeypatch.setattr(admission, "wait", 0.2)
    other = sign(claims(sub="user_01OTHER"))
    assert weigh_in(http, other)["isError"] is False
    empty(admission, MCP)
    empty(admission, ("web", uid))


def test_a_finished_call_gives_its_slot_back(http):
    token = sign()
    for _ in range(3):
        assert weigh_in(http, token)["isError"] is False
    assert call(http, token, "log", {"kind": "bodyweight", "nope": 1})["isError"] is True  # a schema refusal too
    admission = http.app.state.admission
    assert admission._held == {} and admission._all == 0


def test_a_web_post_while_the_person_s_web_slot_is_held_is_the_busy_page_and_writes_nothing(client, monkeypatch):
    sign_in(client)
    user = only_user()
    admission = client.app.state.admission
    fill(admission, ("web", user.id))
    monkeypatch.setattr(admission, "wait", 0.2)
    before, rows = weigh_ins(), call_rows()
    r = post(client, f"/day/{today_of(user).isoformat()}/weigh-in", kg="80")
    assert r.status_code == 503 and r.headers["retry-after"] == "60"
    assert "Busy" in r.text
    assert "Spotter is handling too many requests right now, so nothing was saved." in r.text
    assert "Try again in a minute." in r.text
    assert weigh_ins() == before and call_rows() == rows and admission.refusals["web"] == 1
    empty(admission, ("web", user.id))
    assert admission._held == {}


def test_a_web_post_waits_for_the_person_s_one_slot_rather_than_being_refused(client):
    sign_in(client)
    user = only_user()
    admission = client.app.state.admission
    key = ("web", user.id)
    fill(admission, key)
    threading.Timer(0.3, admission.free, args=(key,)).start()  # the first post ends while the second waits
    before = weigh_ins()
    r = post(client, f"/day/{today_of(user).isoformat()}/weigh-in", kg="80")
    assert r.status_code == 303 and weigh_ins() == before + 1
    assert admission._held == {}


def test_three_posts_of_one_form_at_once_all_end_as_they_would_with_no_slots(client):
    """Guard: one person, one weigh-in form with its key, sent three times at once. None is Busy:
    each waits for the person's one web slot, the first saves and the other two get its kept answer."""
    sign_in(client)
    user = only_user()
    day = today_of(user).isoformat()
    before, answers = weigh_ins(), []
    go = threading.Barrier(3)

    def send():
        go.wait()
        answers.append(post(client, f"/day/{day}/weigh-in", kg="80", key="k" * 32))

    threads = [threading.Thread(target=send) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert [r.status_code for r in answers] == [303, 303, 303]
    assert len({r.headers["location"] for r in answers}) == 1
    assert weigh_ins() == before + 1


@pytest.mark.parametrize("path", ["/settings/stop-assistant", "/settings/stop-health"])
def test_the_take_backs_go_through_while_every_slot_is_held(client, monkeypatch, path):
    sign_in(client)
    user = only_user()
    admission = client.app.state.admission
    fill(admission, ("web", user.id))
    monkeypatch.setattr(admission, "ceiling", 0)  # every app slot held too
    monkeypatch.setattr(admission, "wait", 0.2)
    r = post(client, path)
    assert r.status_code == 303
    box = "assistant" if path.endswith("assistant") else "health"
    assert consent.state(user.id)[box] is None
    empty(admission, ("web", user.id))


def test_the_export_the_delete_sign_out_and_the_owner_routes_take_no_slot(client, monkeypatch):
    free = set(web.ADMISSION_FREE)
    assert {web.export_page, web.delete_account_page, web.consent_page, web.sign_out, web.stop_assistant_page,
            web.stop_health_page} <= free
    assert {endpoint for _, endpoint, _ in web.OWNER_PAGES} <= free
    sign_in(client)
    user = only_user()
    admission = client.app.state.admission
    fill(admission, ("web", user.id))
    monkeypatch.setattr(admission, "ceiling", 0)
    monkeypatch.setattr(admission, "wait", 0.1)
    r = post(client, "/settings/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    r = post(client, "/owner/accounts/status", account_id=str(user.id), action="suspend", reason="x")
    assert r.status_code == 404  # not the owner: the 404, never Busy
    r = post(client, "/settings/delete", key="d" * 32)
    assert r.status_code == 200 and "Your account is deleted" in r.text
    assert admission.refusals["web"] == 0
    empty(admission, ("web", user.id))


def test_sign_out_takes_no_slot(client, monkeypatch):
    sign_in(client)
    user = only_user()
    admission = client.app.state.admission
    fill(admission, ("web", user.id))
    monkeypatch.setattr(admission, "ceiling", 0)
    monkeypatch.setattr(admission, "wait", 0.1)
    r = post(client, "/sign-out")
    assert r.status_code == 303 and admission.refusals["web"] == 0
    empty(admission, ("web", user.id))


# ---------------------------------------------------------------- D3: the windows in memory

def test_a_window_counts_nothing_past_its_limit_and_lets_go_with_time(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(common, "admission_clock", lambda: now[0])
    admission = common.Admission(10, 1.0)
    assert [admission.count("w", 1, 3, 600) for _ in range(3)] == [None, None, None]
    assert admission.count("w", 1, 3, 600) == (4, 10)
    assert admission.count("w", 1, 3, 600) == (4, 10)  # a refusal is not counted
    assert admission.count("w", 2, 3, 600) is None  # another account's window
    now[0] += 600
    assert admission.count("w", 1, 3, 600) is None


def test_windows_with_nothing_recent_are_dropped_once_many_are_held(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(common, "admission_clock", lambda: now[0])
    monkeypatch.setattr(common, "WINDOWS_SWEEP_AT", 3)
    admission = common.Admission(10, 1.0)
    for account in (1, 2, 3):
        admission.count("w", account, 5, 60)
    now[0] += 61
    admission.count("w", 4, 5, 60)
    assert set(admission._times) == {("w", 4)}


def test_a_call_no_service_runs_is_counted_and_meets_the_limit(http, monkeypatch):
    token = sign()
    monkeypatch.setattr(common, "WRITE_LIMIT", 2)
    for _ in range(2):  # refused by the routing, before any service: counted all the same
        assert call(http, token, "log", {"kind": "nope"})["structuredContent"]["error"] != "too_many_writes"
    result = call(http, token, "log", {"kind": "nope"})
    assert result["structuredContent"]["error"] == "too_many_writes"
    assert "3 write calls in the last 10 minutes" in result["structuredContent"]["message"]


@pytest.mark.parametrize("first", ["web", "mcp"])
def test_the_write_window_is_shared_by_mcp_and_the_web(client, monkeypatch, first):
    """Guard: the database count was shared before; the window in memory is one per account too."""
    sign_in(client)
    user = only_user()
    token = sign(claims(sub=WEB_SUBJECT))  # the same account, through the same app's MCP door
    day = today_of(user).isoformat()
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)
    if first == "web":
        assert post(client, f"/day/{day}/weigh-in", kg="80").status_code == 303
        assert weigh_in(client, token, kg=81)["structuredContent"]["error"] == "too_many_writes"
    else:
        assert weigh_in(client, token, kg=81)["isError"] is False
        assert post(client, f"/day/{day}/weigh-in", kg="80").status_code == 429
    assert weigh_ins() == 1


def test_find_food_s_own_limit_is_counted_before_its_row(http, monkeypatch):
    token = sign()
    monkeypatch.setattr(common, "READ_LIMIT", 2)
    for _ in range(2):
        assert call(http, token, "find_food", {"query": "dal"})["isError"] is False
    for _ in range(3):
        result = call(http, token, "find_food", {"query": "dal"})
        assert result["isError"] is True and result["structuredContent"]["error"] == "too_many_reads"
        assert "find_food calls" in result["structuredContent"]["message"]
    # two full rows, then one sparse refused row for the three refusals (one a minute per account, function, code)
    assert rows_of("find_food") == [("read", None), ("read", None), ("refused", "too_many_reads")]


def test_the_sparse_row_holds_the_account_and_nothing_of_the_call(http, monkeypatch):
    token = sign()
    weigh_in(http, token)
    uid = one_user().id
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)
    weigh_in(http, token, kg=81)
    with db.session_scope() as s:
        row = s.scalars(select(CallLog).where(CallLog.error_code == "too_many_writes")).one()
        assert (row.user_id, row.function, row.outcome, row.caller, row.tried, row.notes, row.ms) == (
            uid, "log", "refused", None, None, None, 0)


def test_a_keyed_send_over_the_limit_is_looked_up_read_only(http, monkeypatch):
    """Guard: the key's first look came before the service's count already."""
    token = sign()
    first = weigh_in(http, token, key="k" * 16)
    assert first["isError"] is False
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)  # the window holds one write already: full
    again = weigh_in(http, token, key="k" * 16)
    assert again["content"] == first["content"]  # the kept answer, word for word
    keys = key_rows()
    fresh = weigh_in(http, token, kg=81, key="n" * 16)
    assert fresh["structuredContent"]["error"] == "too_many_writes"
    assert key_rows() == keys  # no key claimed


def test_a_caller_with_no_account_keeps_its_answer_whatever_the_count(http, monkeypatch):
    """Guard: no account is counted in memory before the gate's own answer."""
    monkeypatch.setattr(common, "READS_LIMIT", 1)
    token = sign(claims(sub="user_01NOBODY"), seed=False)
    for _ in range(3):
        result = call(http, token, "whoami")
        assert result["structuredContent"]["error"] == "consent_required"


def test_a_keyed_form_sent_again_over_the_limit_gets_its_kept_answer(client, monkeypatch):
    """Guard: the key's first look came before the service's count already."""
    sign_in(client)
    user = only_user()
    day = today_of(user).isoformat()
    first = post(client, f"/day/{day}/weigh-in", kg="80", key="q" * 32)
    assert first.status_code == 303
    before = weigh_ins()
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)  # the window in memory holds the first: the next write is over
    again = post(client, f"/day/{day}/weigh-in", kg="80", key="q" * 32)
    assert again.status_code == 303 and again.headers["location"] == first.headers["location"]
    assert weigh_ins() == before
    fresh = post(client, f"/day/{day}/weigh-in", kg="81", key="z" * 32)
    assert fresh.status_code == 429  # a new write over the limit: the existing refusal


def test_a_web_write_over_the_limit_writes_one_sparse_row_a_minute(client, monkeypatch):
    sign_in(client)
    user = only_user()
    day = today_of(user).isoformat()
    assert post(client, f"/day/{day}/weigh-in", kg="79", key="f" * 32).status_code == 303
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)  # the window holds that one: every write from here is over
    for n in range(3):
        assert post(client, f"/day/{day}/weigh-in", kg="80", key=f"{n}" * 32).status_code == 429
    with db.session_scope() as s:
        rows = s.scalar(select(func.count()).select_from(CallLog).where(
            CallLog.user_id == user.id, CallLog.error_code == "too_many_writes"))
    assert rows == 1


def test_a_full_write_window_never_stops_the_take_backs_or_the_delete(client, monkeypatch):
    """The write window counts the write functions only, so an account at its write limit can still take back box 3
    and box 2 (the erase) and delete itself."""
    sign_in(client)
    user = only_user()
    admission = client.app.state.admission
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)
    admission.count("w", user.id, 1, common.WRITE_WINDOW_MINUTES * 60)
    assert post(client, f"/day/{today_of(user).isoformat()}/weigh-in", kg="80").status_code == 429
    assert post(client, "/settings/stop-assistant").status_code == 303 and consent.state(user.id)["assistant"] is None
    assert post(client, "/settings/stop-health").status_code == 303 and consent.state(user.id)["health"] is None
    r = post(client, "/settings/delete", key="d" * 32)
    assert r.status_code == 200 and "Your account is deleted" in r.text
    with db.session_scope() as s:
        assert s.get(User, user.id) is None


# ---------------------------------------------------------------- D4: a suspended account's calls

def test_a_suspended_account_s_calls_have_a_window_of_their_own(http, monkeypatch):
    token = sign()
    assert call(http, token, "whoami")["isError"] is False
    uid = one_user().id
    monkeypatch.setattr(common, "READS_LIMIT", 3)
    suspend(uid)
    refreshed = []
    real = mcp_server.users.refresh_user

    def counted(*args, **kwargs):
        refreshed.append(1)
        return real(*args, **kwargs)

    async def no_lookup(*args, **kwargs):
        raise AssertionError("a suspended account's call reached userinfo")

    account = mcp_server.Wrapper._account
    monkeypatch.setattr(mcp_server.users, "refresh_user", counted)
    monkeypatch.setattr(mcp_server.Wrapper, "_account", no_lookup)
    rows = call_rows()
    for _ in range(6):
        result = call(http, token, "whoami")
        assert result["structuredContent"] == mcp_server.ACCOUNT_SUSPENDED  # whatever the count
    assert len(refreshed) == 3  # the refresh only while the suspended window is under the read limit
    assert call_rows() == rows + 1 and rows_of("whoami")[-1] == ("refused", "account_suspended")  # one sparse row
    set_user(uid, status="active")  # lifted: the account is not over its own limits
    monkeypatch.setattr(mcp_server.users, "refresh_user", real)
    monkeypatch.setattr(mcp_server.Wrapper, "_account", account)
    assert call(http, token, "whoami")["isError"] is False
    assert call(http, token, "get_log", {})["isError"] is False


def _rows(user_id: int, function: str, code: str, n: int) -> None:
    now = db.utcnow()
    with db.session_scope() as s:
        for _ in range(n):
            s.add(CallLog(function=function, started_at=now, ms=0, ok=False, error_code=code, result_bytes=0,
                          user_id=user_id, outcome="refused", step="gate"))


def _limit(user_id: int, kind: str, function: str):
    with db.session_scope() as s:
        if kind == "write":
            return common.check_write_limit(s, user_id)
        return common.check_read_limit(s, user_id, function, limit=common.WRITE_LIMIT)


@pytest.mark.parametrize("kind, function", [("write", "log"), ("read", "get_log")])
def test_a_suspended_account_s_sparse_rows_are_not_in_the_database_counts(make_user, kind, function):
    """After a lift, the rows a suspended account's calls left are not counted by the write or read limit; any
    other refused row still is."""
    user = make_user()
    _rows(user.id, function, "account_suspended", common.WRITE_LIMIT + 5)
    assert _limit(user.id, kind, function) is None
    _rows(user.id, function, "invalid_field", common.WRITE_LIMIT + 5)
    assert _limit(user.id, kind, function) is not None


# ---------------------------------------------------------------- D6: the re-check under the lock

@pytest.mark.parametrize("change, code", [(suspend, "account_suspended"), (mark, "consent_required"),
                                          (lambda uid: consent.take_back(uid, "assistant"), "consent_required")],
                         ids=["suspended", "delete started", "box 3 taken back"])
def test_an_mcp_write_meets_a_change_made_after_its_door_and_writes_nothing(http, monkeypatch, change, code):
    token = sign()
    weigh_in(http, token)
    uid, before = one_user().id, weigh_ins()
    at_row_start(monkeypatch, uid, change)
    result = weigh_in(http, token, kg=81)
    assert result["isError"] is True and result["structuredContent"]["error"] == code
    assert weigh_ins() == before


@pytest.mark.parametrize("change", [suspend, mark, lambda uid: consent.take_back(uid, "health")],
                         ids=["suspended", "delete started", "box 2 taken back"])
def test_a_web_write_meets_a_change_made_after_its_gates_and_writes_nothing(client, monkeypatch, change):
    sign_in(client)
    user = only_user()
    before = weigh_ins()
    at_row_start(monkeypatch, user.id, change)
    r = post(client, f"/day/{today_of(user).isoformat()}/weigh-in", kg="80")
    assert r.status_code == 303 and r.headers["location"].endswith("/today") and weigh_ins() == before


def test_a_web_write_does_not_need_box_3_which_its_gates_never_asked_for(client, monkeypatch):
    """Guard: box 3 taken back under a web write: the write lands."""
    sign_in(client)
    user = only_user()
    before = weigh_ins()
    at_row_start(monkeypatch, user.id, lambda uid: consent.take_back(uid, "assistant"))
    r = post(client, f"/day/{today_of(user).isoformat()}/weigh-in", kg="80")
    assert r.status_code == 303 and weigh_ins() == before + 1


def test_a_web_take_back_re_checks_its_gates_under_the_lock(client, monkeypatch):
    """A take-back needs box 1 and no delete started: a delete mark landing between its gates and its lock writes
    nothing, and the person is sent to Today."""
    sign_in(client)
    user = only_user()
    at_row_start(monkeypatch, user.id, mark)
    r = post(client, "/settings/stop-assistant")
    assert r.status_code == 303 and r.headers["location"].endswith("/today")
    assert consent.state(user.id)["assistant"] is not None


def test_the_erase_page_lets_a_refused_re_check_through_and_never_draws_settings_over_it(client, monkeypatch):
    sign_in(client)
    user = only_user()
    assert post(client, f"/day/{today_of(user).isoformat()}/weigh-in", kg="80").status_code == 303
    at_row_start(monkeypatch, user.id, mark)
    r = post(client, "/settings/stop-health")
    assert r.status_code == 303 and r.headers["location"].endswith("/today")
    assert consent.state(user.id)["health"] is not None and weigh_ins() == 1


def test_a_refused_re_check_leaves_no_key_row_and_a_repeat_keeps_its_answer(client, monkeypatch):
    """The re-check runs after the key's look-up (a repeat keeps its answer) and before a new key row."""
    sign_in(client)
    user = only_user()
    day = today_of(user).isoformat()
    first = post(client, f"/day/{day}/weigh-in", kg="80", key="f" * 32)
    assert first.status_code == 303
    keys, before = key_rows(), weigh_ins()
    at_row_start(monkeypatch, user.id, suspend)
    r = post(client, f"/day/{day}/weigh-in", kg="81", key="g" * 32)
    assert r.status_code == 303 and r.headers["location"].endswith("/today")
    assert key_rows() == keys and weigh_ins() == before  # no key left behind, nothing written
    set_user(user.id, status="active")
    again = post(client, f"/day/{day}/weigh-in", kg="80", key="f" * 32)
    assert again.headers["location"] == first.headers["location"] and weigh_ins() == before


@pytest.mark.old_side
def test_a_repeat_that_reaches_the_lock_keeps_its_answer_over_a_change_since_its_gates(client, monkeypatch):
    """D6: under the lock the key is looked up before the re-check. A repeat whose first look, with no lock, misses its
    row (the first send commits just after it) reaches lock_user with the account suspended since its gates: it gets
    its kept answer, not the re-check's refusal. With the re-check ahead of the look-up it would go to Today."""
    sign_in(client)
    user = only_user()
    day = today_of(user).isoformat()
    first = post(client, f"/day/{day}/weigh-in", kg="80", key="f" * 32)
    assert first.status_code == 303
    before, real, missed = weigh_ins(), common._kept, []

    def kept(user_id, key):
        if not missed:  # the look with no lock, before the work: the row is not seen yet
            missed.append(key)
            return None
        return real(user_id, key)

    monkeypatch.setattr(common, "_kept", kept)
    at_row_start(monkeypatch, user.id, suspend)
    again = post(client, f"/day/{day}/weigh-in", kg="80", key="f" * 32)
    assert missed and again.status_code == 303 and again.headers["location"] == first.headers["location"]
    assert weigh_ins() == before


def test_an_mcp_delete_meets_the_switch_turned_down_after_its_door_and_deletes_nothing(http, monkeypatch):
    """Guard: the switch is not in the re-check: delete_entry, the only write the switch can refuse,
    checks it on the row lock_user returned, in its own transaction."""
    token = sign()
    assert weigh_in(http, token, kg=80)["isError"] is False
    user = one_user()
    assert "error" not in services.set_delete_in_chat(user.id, "chat")  # 2026-12-15, delete by link: chat mode
    with db.session_scope() as s:
        entry_id = s.scalar(select(Bodyweight.id).where(Bodyweight.user_id == user.id))
    named = {"kind": "bodyweight", "entry_id": entry_id, "revision": revision_of("bodyweight", entry_id)}
    preview = call(http, token, "delete_entry", named)["structuredContent"]
    at_row_start(monkeypatch, user.id, lambda uid: set_user(uid, claude_can="log"))
    result = call(http, token, "delete_entry", {**named, "confirm": preview["confirm"]})
    assert result["isError"] is True and result["structuredContent"]["error"] == "not_allowed"
    assert weigh_ins() == 1


def test_a_direct_service_call_for_a_suspended_account_is_refused_and_writes_nothing(make_user):
    """Guard: the stores ask whether the account may write (D6, the note of 2026-12-25), with no door before them."""
    user = make_user()
    suspend(user.id)
    assert services.log_bodyweight(user.id, {"kg": 80}, "claude")["error"] == "consent_required" and weigh_ins() == 0


FILLED = {"{date}": "2026-11-09", "{kind}": "bodyweight", "{entry_id}": "1", "{food_id}": "1", "{goal_id}": "1",
          "{routine_id}": "1", "{program_id}": "1"}
POLICY = {"operator_name": "Asha Example", "operator_city": "Testpur", "operator_state": "Teststate",
          "contact_email": CONTACT}  # the policy settings set: policy_gated lets a post through


def _state(uid: int, state: str) -> None:
    if state == "suspended":
        suspend(uid)
    elif state == "marked":
        mark(uid)
    elif state == "no_terms":
        with db.session_scope() as s:
            s.execute(ConsentEvent.__table__.delete().where(ConsentEvent.user_id == uid))
    elif state == "no_health":
        consent.take_back(uid, "health")


def _refused_by_a_gate(r) -> bool:
    location = r.headers.get("location", "")
    return ((r.status_code == 303 and location.endswith("/consent"))
            or "Account suspended" in r.text or "Not finished" in r.text or "Being deleted" in r.text)


def test_every_post_route_s_needs_match_what_its_gates_refuse(web_client):
    """Each POST route's needs are read off its built handler, and they are exactly what its gates refuse: a
    suspended account when active, a marked one when no_delete (the delete's own page excepted: its gate refuses a
    marked account, its own writes never are), and each box named. The owner's routes carry none."""
    probe = web_client(**POLICY)
    routes = [r for r in probe.app.routes if getattr(r, "methods", None) and "POST" in r.methods]
    assert len(routes) > 20
    for route in routes:
        needs = getattr(route.endpoint, "needs", "absent")
        assert needs is None or isinstance(needs, common.Needs), route.path
        if route.path.startswith("/owner/"):
            assert needs is None, route.path
            continue
        path = route.path
        for marker, value in FILLED.items():
            path = path.replace(marker, value)
        n = needs or common.NO_NEEDS
        for state in ("suspended", "marked", "no_terms", "no_health"):
            set_all(status="active", delete_started_at=None)
            client = web_client(**POLICY)
            sign_in(client)
            _state(only_user().id, state)
            r = post(client, path)
            expected = {"suspended": n.active, "marked": n.no_delete, "no_terms": "terms" in n.boxes,
                        "no_health": "health" in n.boxes}[state]
            if route.path == "/settings/delete" and state == "marked":
                expected = True  # its gate refuses a marked account; its own writes are not checked again for it
            assert _refused_by_a_gate(r) == expected, (route.path, state, needs, r.status_code,
                                                       r.headers.get("location"))


def set_all(**values) -> None:
    with db.session_scope() as s:
        s.execute(update(User).values(**values))


def test_the_route_needs_are_read_off_the_gates(client):
    """D6's examples: a take-back needs box 1 and no delete started; delete account's writes need no box and are
    not refused by the mark they set; a log write needs an active account, no delete started and boxes 1 and 2."""
    needs = {r.path: r.endpoint.needs for r in client.app.routes
             if getattr(r, "methods", None) and "POST" in r.methods}
    for path in ("/settings/stop-assistant", "/settings/stop-health"):
        assert (needs[path].no_delete, needs[path].boxes) == (True, ("terms",)), path
    assert needs["/settings/delete"] == common.Needs(False, False, ())
    assert needs["/day/{date}/weigh-in"] == common.Needs(True, True, ("terms", "health"))
    assert needs["/settings"] == common.Needs(True, True, ("terms", "health"))
    assert all(needs[path] is None for path in needs if path.startswith("/owner/"))


# ---------------------------------------------------------------- D10: a kept answer too large to keep

def test_a_key_whose_answer_is_too_large_answers_the_next_send_at_once(http, monkeypatch):
    monkeypatch.setattr(common, "ANSWER_MAX", 10)  # every answer too large to keep; ANSWER_WAIT stays 2 s
    token = sign()
    assert weigh_in(http, token, key="z" * 16)["isError"] is False
    began = time.monotonic()
    again = weigh_in(http, token, key="z" * 16)
    assert again["structuredContent"]["error"] == "already_done"
    assert time.monotonic() - began < common.ANSWER_WAIT  # never waited for an answer that will not come
    with db.session_scope() as s:
        assert s.scalars(select(Receipt.answer)).all() == [None]


# ---------------------------------------------------------------- D13: the two resources

def test_resource_reads_are_counted_and_refused_past_the_read_limit(http, monkeypatch):
    token = sign()
    monkeypatch.setattr(common, "READS_LIMIT", 2)
    for uri in ("spotter://exercises", "spotter://can-and-cant"):
        r = rpc(http, "resources/read", {"uri": uri}, token=token)
        assert r.status_code == 200 and "result" in r.json(), r.text
    r = rpc(http, "resources/read", {"uri": "spotter://exercises"}, token=token)
    assert "error" in r.json() and "read calls in the last" in r.json()["error"]["message"]
    other = sign(claims(sub="user_01OTHER"))
    r = rpc(http, "resources/read", {"uri": "spotter://exercises"}, token=other)
    assert "result" in r.json()  # counted per token subject


def test_a_resource_read_is_still_open_to_any_valid_token(http):
    """Guard: a token with no account reads both."""
    token = sign(claims(sub="user_01NOBODY"), seed=False)
    for uri in ("spotter://exercises", "spotter://can-and-cant"):
        assert "result" in rpc(http, "resources/read", {"uri": uri}, token=token).json()


def test_the_exercise_list_is_built_once_per_server(http, monkeypatch):
    token = sign()
    built = []
    real = services.all_exercises
    monkeypatch.setattr(services, "all_exercises", lambda: built.append(1) or real())
    answers = [rpc(http, "resources/read", {"uri": "spotter://exercises"}, token=token).json() for _ in range(3)]
    assert built == [1] and answers[0]["result"] == answers[2]["result"]


def test_two_first_reads_at_once_build_the_exercise_list_once(http, monkeypatch):
    """D13: the first load is under one lock per server, so a second read landing while the first builds waits for it
    and reads the list it built. Without the lock both build (each meets the other inside the build)."""
    token = sign()
    built, real = [], services.all_exercises
    meet = threading.Barrier(2, timeout=1)

    def build():
        built.append(1)
        try:
            meet.wait()  # a second build, if there is one, meets this one here
        except threading.BrokenBarrierError:
            pass
        return real()

    monkeypatch.setattr(services, "all_exercises", build)
    go, answers = threading.Barrier(2), []

    def read():
        go.wait()
        answers.append(rpc(http, "resources/read", {"uri": "spotter://exercises"}, token=token).json())

    threads = [threading.Thread(target=read) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert built == [1] and answers[0]["result"] == answers[1]["result"]
    again = rpc(http, "resources/read", {"uri": "spotter://exercises"}, token=token).json()
    assert built == [1] and again["result"] == answers[0]["result"]


# ---------------------------------------------------------------- D14: no crash text

SENTINEL = "SENTINEL-9f3c-crash-words"


def _crash(*args, **kwargs):
    raise RuntimeError(SENTINEL)


async def _crash_async(*args, **kwargs):
    raise RuntimeError(SENTINEL)


async def _library_crash(*args, **kwargs):
    from mcp.server.mcpserver.exceptions import UnexpectedToolError

    raise UnexpectedToolError(f"Error executing tool log: {SENTINEL}")


@pytest.mark.parametrize("step", ["slot_key", "slot", "get_tool", "misfit", "library"])
def test_a_crash_at_each_step_before_the_wrapper_answers_internal_error_without_its_text(http, monkeypatch, step):
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.tools import ToolManager

    token = sign()
    if step == "slot_key":
        monkeypatch.setattr(mcp_server, "slot_key", _crash)
    elif step == "slot":
        monkeypatch.setattr(common.Admission, "slot", _crash_async)
    elif step == "get_tool":
        monkeypatch.setattr(ToolManager, "get_tool", _crash)
    elif step == "misfit":
        monkeypatch.setattr(mcp_server, "misfit", _crash)
    else:
        monkeypatch.setattr(MCPServer, "call_tool", _library_crash)
    result = weigh_in(http, token)
    assert result["isError"] is True and result["structuredContent"]["error"] == "internal_error"
    assert SENTINEL not in json.dumps(result)


def test_an_unknown_tool_still_says_unknown_tool(http):
    """Guard."""
    result = call(http, sign(), "no_such_function", {})
    assert result["isError"] is True and "Unknown tool" in result["content"][0]["text"]


# ---------------------------------------------------------------- D15: the headers

def test_health_ready_and_the_413_carry_nosniff_and_no_store(http):
    answers = {"/health": http.get("/health"), "/ready": http.get("/ready"),
               "413": http.post("/mcp", content=b"x" * (MAX_BODY_BYTES + 1), headers=HEADERS)}
    assert answers["413"].status_code == 413
    for name, r in answers.items():
        assert r.headers["x-content-type-options"] == "nosniff", name
        assert r.headers["cache-control"] == "no-store", name


# ---------------------------------------------------------------- D3 and D4: the database floor and the sparse rows

LIMIT_SPARSE = [("write", "log", "too_many_writes"), ("read", "get_log", "too_many_reads"),
                ("write", "log", "too_many_reads"), ("read", "get_log", "too_many_writes")]


@pytest.mark.parametrize("kind, function, code", LIMIT_SPARSE)
def test_the_sparse_rows_of_the_two_limit_refusals_are_not_in_the_database_counts(make_user, monkeypatch, kind,
                                                                                    function, code):
    """D3: the rows calllog.refused_row writes for a call over a limit in memory are left out of the write and read
    limits' database count, as D4 leaves out a suspended account's: they lengthen no throttle."""
    monkeypatch.setattr(calllog, "start_sweep", lambda: None)  # no clean-up thread beside the test
    monkeypatch.setattr(common, "WRITE_LIMIT", 3)
    user = make_user()
    for _ in range(common.WRITE_LIMIT + 5):
        assert calllog.refused_row(function, db.utcnow(), code, user.id) is not None
    assert _limit(user.id, kind, function) is None


@pytest.mark.parametrize("kind, function, code", LIMIT_SPARSE[:2])
def test_a_full_call_refused_by_a_limit_still_counts_a_guard(make_user, monkeypatch, kind, function, code):
    """Guard: a call through a door has its caller on its row; refused by a limit, it still counts, as
    tests/test_feedback.py's write limit counts it. Only the sparse rows, with no caller, are left out."""
    monkeypatch.setattr(common, "WRITE_LIMIT", 3)
    user = make_user()
    now = db.utcnow()
    with db.session_scope() as s:
        s.add_all(CallLog(function=function, started_at=now, ms=1, ok=False, error_code=code, result_bytes=0,
                          user_id=user.id, caller="claude", outcome="refused", step="limit")
                  for _ in range(common.WRITE_LIMIT + 5))
    assert _limit(user.id, kind, function) is not None


def test_rows_with_no_code_and_no_caller_still_count_a_guard(make_user, monkeypatch):
    """Guard: a row with no error code and no caller (as tests plant them, and as the base counted them) is counted: the
    rule leaves out only a limit refusal's sparse row."""
    monkeypatch.setattr(common, "WRITE_LIMIT", 3)
    user = make_user()
    with db.session_scope() as s:
        s.add_all(CallLog(user_id=user.id, function="log", started_at=db.utcnow(), ms=1, ok=True, result_bytes=1)
                  for _ in range(common.WRITE_LIMIT + 1))
    assert _limit(user.id, "write", "log") is not None


def test_a_second_read_landing_inside_the_first_build_waits_for_it(http, monkeypatch):
    """D13: the first build is held until the second read has been counted, the step just before its look at the
    list, so the second read is sure to land while the first builds (no wait here can run out into a pass). With the
    one lock per server it waits and reads the list the first built: one build."""
    token = sign()
    built, real = [], services.all_exercises
    counted, second, real_count = [], threading.Event(), common.Admission.count
    first_building, reached = threading.Event(), []

    def count(self, kind, *args, **kwargs):
        answer = real_count(self, kind, *args, **kwargs)
        if kind == "resource":
            counted.append(1)
            if len(counted) == 2:
                second.set()
        return answer

    def build():
        built.append(1)
        if len(built) == 1:
            first_building.set()
            reached.append(second.wait(10))  # held until the second read is counted
        return real()

    monkeypatch.setattr(common.Admission, "count", count)
    monkeypatch.setattr(services, "all_exercises", build)
    answers = []

    def read():
        answers.append(rpc(http, "resources/read", {"uri": "spotter://exercises"}, token=token).json())

    first = threading.Thread(target=read)
    first.start()
    assert first_building.wait(10)
    then = threading.Thread(target=read)
    then.start()
    first.join(20)
    then.join(20)
    assert reached == [True] and len(answers) == 2
    assert built == [1] and answers[0]["result"] == answers[1]["result"]


def test_a_second_read_inside_the_first_build_is_seen_waiting_at_the_lock_itself_a_guard(make_client, monkeypatch):
    """Guard, D13: the first build is held until the second read is seen waiting at the server's one lock itself (the
    lock's own count of tasks waiting on it), with a bounded wait whose answer is asserted: with no lock the second
    read never waits there, and this fails every time. Then the second read reads the list the first built: one
    build."""
    import anyio

    locks, real_lock = [], anyio.Lock

    class RecordedAnyio:
        """mcp_server's anyio, each Lock it makes recorded."""

        def __getattr__(self, name):
            return getattr(anyio, name)

        @staticmethod
        def Lock(*args, **kwargs):  # noqa: N802 - anyio's own name
            lock = real_lock(*args, **kwargs)
            locks.append(lock)
            return lock

    monkeypatch.setattr(mcp_server, "anyio", RecordedAnyio())
    http = make_client()
    assert len(locks) == 1  # the server's one lock for the first build
    building, token = locks[0], sign()
    built, real, reached, first_building = [], services.all_exercises, [], threading.Event()

    def build():
        built.append(1)
        if len(built) == 1:
            first_building.set()
            until = time.monotonic() + 10
            while building.statistics().tasks_waiting < 1 and time.monotonic() < until:
                time.sleep(0.01)
            reached.append(building.statistics().tasks_waiting >= 1)  # the second read waits at the lock
        return real()

    monkeypatch.setattr(services, "all_exercises", build)
    answers = []

    def read():
        answers.append(rpc(http, "resources/read", {"uri": "spotter://exercises"}, token=token).json())

    first = threading.Thread(target=read)
    first.start()
    assert first_building.wait(10)
    then = threading.Thread(target=read)
    then.start()
    first.join(20)
    then.join(20)
    assert reached == [True] and len(answers) == 2
    assert built == [1] and answers[0]["result"] == answers[1]["result"]
