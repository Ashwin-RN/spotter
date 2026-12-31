"""Security part 1, the edge and the logs (docs/contracts/security-edge.md): the attack tests, one section a
test of its "Tests" list. Nothing here touches the network: the provider and the sign-in seam are the fakes of
tests/test_web.py, the clock of /ready is main.ready_clock, and the server's own error line is written the way
uvicorn writes it (logger uvicorn.error, the exception as exc_info)."""

import asyncio
import base64
import dataclasses
import io
import json
import logging
import re
import threading

import anyio
import itsdangerous
import pytest
from sqlalchemy.exc import OperationalError
from starlette.requests import Request

from app import main, services, users, web
from app.main import create_app
from app.mcp_server import SpotterServer

from .conftest import rpc, settings, whoami
from .test_web import (  # noqa: F401 - fixtures
    METADATA_PATH, SESSION_SECRET, SITE, WEB, client, csrf_of, only_user, seam, session_of, sign_in, web_client,
)

SENTINEL = "sentinel-7c41-a-stored-value"
LOCAL = "http://localhost:8000"
SERVER_LINE = "Exception in ASGI application\n"  # what uvicorn's h11 and httptools write, with exc_info=exc


def as_the_server_logs(exc: BaseException) -> None:
    """The line the server writes about an exception that left the app."""
    logging.getLogger("uvicorn.error").error(SERVER_LINE, exc_info=exc)


def assert_clean(logs, kind: str) -> None:
    """No captured line, as formatted, holds the sentinel; at least one names the exception's type."""
    assert logs.records, "nothing was logged"
    assert SENTINEL not in logs.text
    for record in logs.records:
        assert SENTINEL not in record.getMessage()
    assert kind in logs.text


# ---------------------------------------------------------------- 1: a signed-out POST is refused unread

ONE_MIB = 1024 * 1024
BOUNDARY = "edge-boundary-5e1f"


def one_mib_form() -> bytes:
    """A multipart body of exactly 1 MiB, the most BodyLimit lets through: one field and its filler."""
    head = f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="time_zone"\r\n\r\n'.encode()
    tail = f"\r\n--{BOUNDARY}--\r\n".encode()
    body = head + b"x" * (ONE_MIB - len(head) - len(tail)) + tail
    assert len(body) == ONE_MIB
    return body


@pytest.fixture
def form_reads(monkeypatch) -> list[str]:
    """Every path whose request had its form read, through the seam every reader uses (Request.form)."""
    reads: list[str] = []
    real = Request.form

    def form(self, *args, **kwargs):
        reads.append(self.url.path)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Request, "form", form)
    return reads


@pytest.mark.parametrize("path", ["/settings", "/sign-out", "/day/2026-11-09/weigh-in"])
def test_a_signed_out_post_of_a_mib_is_refused_before_its_form_is_read(client, form_reads, path):
    r = client.post(path, content=one_mib_form(),
                    headers={"content-type": f"multipart/form-data; boundary={BOUNDARY}"})
    assert r.status_code == 403 and "Form expired" in r.text
    assert form_reads == []


def test_a_signed_out_visitor_mid_sign_in_holds_no_token_and_is_refused_unread(client, form_reads):
    client.get("/sign-in/go")  # the session now holds the sign-in state, and still no form token
    r = client.post("/settings", data={"time_zone": "UTC", "csrf_token": "guessed"})
    assert r.status_code == 403 and form_reads == []


def test_signed_in_a_wrong_token_is_403_as_before(client, form_reads):
    sign_in(client, zone=None)
    assert set(form_reads) == {"/consent"}
    form_reads.clear()
    r = client.post("/settings", data={"time_zone": "UTC", "csrf_token": "wrong-token"})
    assert r.status_code == 403 and "Form expired" in r.text
    assert form_reads == ["/settings"]  # read and compared, as before
    assert only_user().time_zone is None
    good = client.post("/settings", data={"time_zone": "UTC", "csrf_token": csrf_of(client)})
    assert good.status_code in (200, 303) and only_user().time_zone == "UTC"


# ---------------------------------------------------------------- 2: no log line carries an error's message

def test_a_page_crash_logs_its_type_and_never_its_message(client, monkeypatch, logs):
    def crash(*args, **kwargs):
        raise RuntimeError(SENTINEL)

    monkeypatch.setattr(web, "current_user", crash)
    with pytest.raises(RuntimeError) as caught:
        client.get("/")
    as_the_server_logs(caught.value)
    assert_clean(logs, "RuntimeError")


def test_a_lost_database_on_a_page_logs_its_type_and_never_its_message(client, monkeypatch, logs):
    def down(*args, **kwargs):
        raise OperationalError("SELECT 1", {}, Exception(SENTINEL))

    monkeypatch.setattr(users, "find_user", down)
    r = sign_in(client)
    assert r.status_code == 503 and "cannot reach its database" in r.text
    assert_clean(logs, "OperationalError")
    assert re.search(r"^  .+:\d+ in \w+$", logs.text, re.M)  # with its frames


def test_a_web_write_crash_logs_its_type_and_never_its_message(client, monkeypatch, logs):
    sign_in(client)
    token = csrf_of(client)

    def crash(*args, **kwargs):
        raise AttributeError(SENTINEL)

    monkeypatch.setattr(services, "update_settings", crash)
    with pytest.raises(AttributeError) as caught:
        client.post("/settings", data={"time_zone": "UTC", "csrf_token": token})
    as_the_server_logs(caught.value)
    assert_clean(logs, "AttributeError")


# ---------------------------------------------------------------- 3: the filter on the server's error logger

def spotter_filters() -> list[logging.Filter]:
    return [f for f in logging.getLogger("uvicorn.error").filters if type(f).__module__ == main.__name__]


def raised(message: str) -> BaseException:
    try:
        raise ValueError(message)
    except ValueError as exc:
        return exc


def error_record(message: str = "Exception in %s\n", args: tuple = ("ASGI application",)) -> logging.LogRecord:
    exc = raised(SENTINEL)
    return logging.getLogger("uvicorn.error").makeRecord(
        "uvicorn.error", logging.ERROR, __file__, 1, message, args, (type(exc), exc, exc.__traceback__))


def test_the_server_s_error_line_keeps_the_type_and_frames_and_drops_the_message():
    main._set_up_logging()
    record = error_record()
    assert logging.getLogger("uvicorn.error").filter(record)
    out = logging.Formatter("%(levelname)s %(message)s").format(record)
    assert SENTINEL not in out
    assert out.startswith("ERROR Exception in ASGI application\nValueError\n")
    assert re.search(r"test_edge\.py:\d+ in raised$", out, re.M)
    assert record.exc_info is None and record.exc_text is None


def test_the_filter_is_added_once():
    main._set_up_logging()
    main._set_up_logging()
    assert len(spotter_filters()) == 1


def test_a_record_with_no_exception_is_untouched():
    main._set_up_logging()
    record = logging.LogRecord("uvicorn.error", logging.INFO, __file__, 1, "Started server process [%d]", (42,), None)
    before = dict(record.__dict__)
    assert logging.getLogger("uvicorn.error").filter(record)
    assert record.__dict__ == before and record.getMessage() == "Started server process [42]"


# ---------------------------------------------------------------- 3, fix round: the library's own lines

@pytest.fixture
def library_lines():
    """What Spotter's handler on the MCP library's logger writes, read from its real stream (a StringIO in its
    place for the test, put back after)."""
    handler = main.library_handler()
    assert handler is not None
    stream = io.StringIO()
    before = handler.setStream(stream)
    try:
        yield stream
    finally:
        handler.setStream(before)


class _Kept(logging.Handler):
    """Keeps every record it is handed."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def test_a_library_crash_outside_the_wrapper_writes_its_type_and_frames_and_never_its_message(
        make_client, token_for, monkeypatch, library_lines):
    client = make_client()

    async def crash(self):
        raise RuntimeError(SENTINEL)

    monkeypatch.setattr(SpotterServer, "list_tools", crash)  # outside Wrapper.call's try
    root = logging.getLogger()
    kept = _Kept()  # where the library's basicConfig handler sits: pytest's own capture also hangs on mcp itself
    root.addHandler(kept)
    try:
        rpc(client, "tools/list", token=token_for())
    finally:
        root.removeHandler(kept)
    out = library_lines.getvalue()
    assert out.startswith("ERROR mcp.") and "\nRuntimeError\n" in out
    assert re.search(r"^  .+test_edge\.py:\d+ in crash$", out, re.M)  # with its frames
    assert SENTINEL not in out and "Traceback" not in out
    assert not [r for r in kept.records if r.name.startswith("mcp")]  # nothing went on to the root logger


def test_two_apps_give_the_library_one_handler_and_no_way_to_root(provider):
    create_app(settings(), fetch=provider.fetch)
    create_app(settings(), fetch=provider.fetch)
    library = logging.getLogger("mcp")
    assert [h.get_name() for h in library.handlers].count(main.LIBRARY_HANDLER) == 1
    assert library.propagate is False and library.level == logging.WARNING


def test_a_library_line_with_no_exception_is_written_untouched(provider, library_lines):
    create_app(settings(), fetch=provider.fetch)
    record = logging.LogRecord("mcp.server.streamable_http_manager", logging.WARNING, __file__, 1,
                               "Refusing to open a new session: %d sessions are already open", (7,), None)
    before = dict(record.__dict__)
    assert main.library_handler().filter(record)
    assert {k: v for k, v in record.__dict__.items() if k != "request_id"} == before
    logging.getLogger("mcp.server.streamable_http_manager").warning(
        "Refusing to open a new session: %d sessions are already open", 7)
    assert library_lines.getvalue() == (
        "WARNING mcp.server.streamable_http_manager [-]: Refusing to open a new session: 7 sessions are already open\n")


# ---------------------------------------------------------------- 4: /ready is held and single

@pytest.fixture
def clock(monkeypatch) -> list[float]:
    now = [1000.0]
    monkeypatch.setattr(main, "ready_clock", lambda: now[0])
    return now


@pytest.fixture
def heads(monkeypatch):
    """Counts the reads of the database's revision; `gate` holds each read until it is set, `at` is what the
    database says (None: what it really says)."""

    class Heads:
        reads = 0
        gate = threading.Event()
        at: tuple | None = None

    real = main._database_heads

    def counted():
        Heads.reads += 1
        assert Heads.gate.wait(10)
        return Heads.at if Heads.at is not None else real()

    Heads.gate.set()
    monkeypatch.setattr(main, "_database_heads", counted)
    return Heads


async def get(app, path: str = "/ready") -> tuple[int, str]:
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "https",
             "path": path, "raw_path": path.encode(), "root_path": "", "query_string": b"",
             "headers": [(b"host", b"spotter.example.app")], "client": ("127.0.0.1", 1),
             "server": ("spotter.example.app", 443)}
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    await app(scope, receive, send)
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    return status, b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body").decode()


def at_once(app, count: int, gate: threading.Event) -> list[tuple[int, str]]:
    """`count` calls of /ready started together; the database read is let go only after every one has started."""
    answers: list[tuple[int, str]] = []

    async def one():
        answers.append(await get(app))

    async def let_go():
        gate.set()

    async def run():
        async with anyio.create_task_group() as group:
            for _ in range(count):
                group.start_soon(one)
            group.start_soon(let_go)  # last: every call has started and reached its first wait

    gate.clear()
    anyio.run(run)
    return answers


def ready_app(provider):
    return create_app(settings(**WEB), fetch=provider.fetch)


def test_fifty_at_once_and_more_inside_the_hold_read_the_database_once(provider, clock, heads):
    assert main.READY_HOLD_SECONDS == 5
    app = ready_app(provider)
    assert at_once(app, 50, heads.gate) == [(200, "OK")] * 50
    assert heads.reads == 1
    clock[0] += main.READY_HOLD_SECONDS - 0.01
    assert anyio.run(get, app) == (200, "OK") and heads.reads == 1
    clock[0] += 0.01  # the hold is over
    assert anyio.run(get, app) == (200, "OK") and heads.reads == 2
    assert anyio.run(get, app) == (200, "OK") and heads.reads == 2


def test_a_503_is_held_the_same_way(provider, clock, heads):
    heads.at = ("0011",)
    app = ready_app(provider)
    assert at_once(app, 20, heads.gate) == [(503, "Not ready: migration")] * 20 and heads.reads == 1
    heads.at = None  # the database is at the head now
    clock[0] += main.READY_HOLD_SECONDS - 0.01
    assert anyio.run(get, app) == (503, "Not ready: migration") and heads.reads == 1
    clock[0] += 0.01
    assert anyio.run(get, app) == (200, "OK") and heads.reads == 2


def test_a_fresh_app_reads_afresh(provider, clock, heads):
    first = ready_app(provider)
    assert anyio.run(get, first) == (200, "OK") and heads.reads == 1
    heads.at = ("0011",)
    second = ready_app(provider)  # the same moment by the clock
    assert anyio.run(get, second) == (503, "Not ready: migration") and heads.reads == 2
    assert anyio.run(get, first) == (200, "OK") and heads.reads == 2  # the first app keeps its own answer


def test_health_is_not_held(provider, clock, heads):
    app = ready_app(provider)
    assert [anyio.run(get, app, "/health") for _ in range(3)] == [(200, "OK")] * 3 and heads.reads == 0


def test_a_cancelled_leader_still_holds_its_answer_for_the_waiter(provider, clock, heads):
    """The leader's request task is cancelled natively (Task.cancel, which uvicorn sends its request tasks when a
    graceful shutdown runs out of time) while its check reads the database: the check still ends and holds its
    answer, and the waiter takes it."""
    app = ready_app(provider)

    async def run():
        leader = asyncio.create_task(get(app))
        with anyio.fail_after(10):
            while heads.reads == 0:  # the leader's check is in the database read, held by the gate
                await anyio.sleep(0.01)
        waiter = asyncio.create_task(get(app))
        await anyio.sleep(0.05)  # the waiter is waiting on the leader's check
        leader.cancel()
        with pytest.raises(asyncio.CancelledError):
            await leader  # ended before the gate opens
        heads.gate.set()
        return await waiter

    heads.at = ("0011",)
    heads.gate.clear()
    assert anyio.run(run) == (503, "Not ready: migration") and heads.reads == 1


def test_a_check_task_cancelled_before_it_ran_does_not_stop_later_calls(heads):
    """A check task cancelled before its first step never reaches its finally, so it stays as the running check.
    A later call sees it is done and starts a fresh check, rather than waiting on it for ever."""
    check = main.ReadyCheck()

    async def run():
        dead = asyncio.ensure_future(asyncio.sleep(0))
        dead.cancel()
        with pytest.raises(asyncio.CancelledError):
            await dead
        check.running = dead  # what a check cancelled before its first step leaves behind
        return await check.answer()

    heads.at = ("0011",)
    assert anyio.run(run) == "migration" and heads.reads == 1


# ---------------------------------------------------------------- 5: a public site needs its own secret

NO_SECRET = "SESSION_SECRET is not set"


def get_pages() -> list[str]:
    """Every GET address of the signed-in pages, with a sample value in each parameter."""
    rows = [(path, methods) for path, _, methods in web.PAGES + web.OWNER_PAGES]
    rows += [(path, ["GET"]) for path, _ in web.CARD_ADDRESSES]
    return [re.sub(r"\{[^}]+\}", "1", path) for path, methods in rows if "GET" in methods]


def test_a_public_site_with_no_session_secret_turns_web_sign_in_off(web_client, token_for, logs):
    client = web_client(session_secret=None)
    reason = web.problem(settings(**{**WEB, "session_secret": None}))
    assert reason is not None and reason.startswith(NO_SECRET)
    assert NO_SECRET in logs.text
    for path in ["/sign-in", "/auth/callback", *get_pages()]:
        r = client.get(path)
        assert r.status_code == 503 and "Not set up yet" in r.text and NO_SECRET in r.text, path
        assert "set-cookie" not in r.headers, path
    assert client.get("/").status_code == 200
    assert whoami(client, token_for())["email"] == "asha@example.com"  # MCP is untouched


@pytest.mark.parametrize("site", [LOCAL, "http://127.0.0.1:8000"])
def test_a_local_http_site_with_no_secret_still_signs_in(web_client, site):
    client = web_client(base_url=site, mcp_resource_url=site + "/mcp", session_secret=None)
    assert web.problem(settings(**{**WEB, "mcp_resource_url": site + "/mcp", "session_secret": None})) is None
    r = sign_in(client)
    assert r.status_code == 303
    assert client.get("/settings").status_code == 200


def test_the_new_reason_names_the_setting_never_a_value():
    reason = web.problem(settings(**{**WEB, "session_secret": None}))
    for value in (WEB["workos_api_key"], WEB["workos_client_id"], SESSION_SECRET):
        assert value not in reason
    assert chr(0x2014) not in reason and chr(0x2013) not in reason  # no em or en dash


# ---------------------------------------------------------------- 6: the derived key signs nothing

def test_a_cookie_signed_with_the_derived_key_is_refused_when_a_secret_is_set(client):
    sign_in(client)
    data = session_of(client)
    assert data.get(web.USER) == only_user().id
    derived = dataclasses.replace(settings(**WEB), session_secret=None).session_key
    assert derived is not None and derived != SESSION_SECRET

    def plant(key: str) -> None:
        value = itsdangerous.TimestampSigner(key).sign(base64.b64encode(json.dumps(data).encode())).decode()
        client.cookies.clear()
        client.cookies.set(web.SESSION_COOKIE, value, domain=client.base_url.host)

    plant(derived)
    r = client.get("/settings")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in"
    plant(SESSION_SECRET)
    assert client.get("/settings").status_code == 200  # the same session, signed with the secret, is good


# ---------------------------------------------------------------- 7: MCP's answers carry the three headers

MCP_HEADERS = {"x-content-type-options": "nosniff", "cache-control": "no-store"}
HSTS = {k.lower(): v for k, v in web.HSTS.items()}


def test_mcp_answers_carry_nosniff_no_store_and_hsts(client, token_for):
    out = rpc(client, "tools/call", {"name": "whoami", "arguments": {}})
    good = rpc(client, "tools/call", {"name": "whoami", "arguments": {}}, token=token_for())
    assert (out.status_code, good.status_code) == (401, 200) and good.json()["result"]["isError"] is False
    for r in (out, good):
        for name, value in {**MCP_HEADERS, **HSTS}.items():
            assert r.headers.get(name) == value, (r.status_code, name)
        assert "x-frame-options" not in r.headers and "content-security-policy" not in r.headers
    meta = client.get(METADATA_PATH)
    assert meta.status_code == 200 and meta.headers["x-content-type-options"] == "nosniff"
    assert meta.headers["cache-control"] == "public, max-age=3600"  # the library's own, kept
    assert meta.headers["strict-transport-security"] == web.HSTS["Strict-Transport-Security"]
    assert "x-frame-options" not in meta.headers


def test_on_an_http_site_mcp_answers_carry_no_hsts(web_client):
    client = web_client(base_url=LOCAL, mcp_resource_url=LOCAL + "/mcp")
    r = rpc(client, "initialize")
    assert r.status_code == 401
    assert {name: r.headers.get(name) for name in MCP_HEADERS} == MCP_HEADERS
    assert "strict-transport-security" not in r.headers


@pytest.mark.parametrize("at, status", [(None, 200), (("0011",), 503)])
def test_health_and_ready_carry_hsts_on_an_https_site(client, heads, at, status):
    """Added 2026-12-09 after the outside scan: /health and /ready gain HSTS on an https site, as MCP's answers."""
    heads.at = at
    answers = {"/health": client.get("/health"), "/ready": client.get("/ready")}
    assert (answers["/health"].status_code, answers["/ready"].status_code) == (200, status)
    for path, r in answers.items():
        for name, value in {**MCP_HEADERS, **HSTS}.items():
            assert r.headers.get(name) == value, (path, name)


def test_on_an_http_site_health_and_ready_carry_no_hsts(web_client, heads):
    client = web_client(base_url=LOCAL, mcp_resource_url=LOCAL + "/mcp")
    for path in ("/health", "/ready"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert {name: r.headers.get(name) for name in MCP_HEADERS} == MCP_HEADERS, path
        assert "strict-transport-security" not in r.headers, path


def test_the_pages_headers_are_unchanged(client):
    expected = {k.lower(): v for k, v in web.headers_for(settings(**WEB)).items()}
    pages = [client.get("/"), client.get("/sign-in"), client.get("/no-such-page")]
    sign_in(client)
    pages += [client.get("/settings")]
    for r in pages[:-1]:
        assert {name: r.headers.get(name) for name in expected} == expected, r.url
    # The 4 pages behind the tabs load one another ahead, so they alone may ask Spotter's own address (his yes, 2026-12-28).
    ahead = {**expected, "content-security-policy": expected["content-security-policy"] + "; connect-src 'self'"}
    assert {name: pages[-1].headers.get(name) for name in expected} == ahead
    static = client.get("/static/site/signed-in.css")
    assert static.headers["cache-control"] == web.STATIC_CACHE
