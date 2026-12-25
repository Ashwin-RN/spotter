"""The Spotter server: /health, /ready, the web pages and the MCP endpoint at /mcp.

The app is built by create_app(settings), which first makes those settings the process-wide ones (the
database, the user lookup and the link helper all read them). The two halves fail closed on their own:
- Without a usable AUTHKIT_DOMAIN and MCP_RESOURCE_URL, /mcp returns 503 and no token is accepted,
  and the web pages say sign-in is not set up. /health and /ready still answer.
- Without the WorkOS values, the web pages say sign-in is not set up and MCP still works.

The app starts unless the settings and the database disagree (_may_start): with no database, or one that cannot be
reached, it starts, says so once in the log and answers both of these.

/health says OK without looking at anything. /ready (contract hardening.md, decision 14) also reads the database's
revision, with alembic's own migration context in a worker thread: 200 OK when it is the code's head revision, the
new stores' settings fit each other and the database, and, once a store has switched, the database's role has every
right the code needs (Stage 11, B2). Else 503 and one word: database, migration, settings or rights, never an error's
text. The log says which settings, or which objects and rights, by name. The head is read from migrations/ on the
first /ready and then kept, so a missing folder answers 503 and never stops the app at start. Neither is behind the
page limit, and neither writes a call-log row. Each app holds its /ready answer for READY_HOLD_SECONDS, and only one
check runs at a time (security-edge.md, decision 3), so a flood of /ready costs one database check a hold.

The session cookie is attached only to the web routes, so /mcp and /.well-known/ never read or set it.
/robots.txt and /sitemap.xml (web.listing_routes) come after the web routes in both arms, with no session either.
Last of all, web.fallback at "/": /mcp, /.well-known and anything under them go to the MCP app as before,
and every other path no route answered gets the designed 404 page with the page header.

Around the whole app, BodyLimit: a request body over MAX_BODY_BYTES is answered 413 before any route reads
it. The largest real body, an import_entries call of 200 rows, is far under it. The import page's send on the folded
surface takes IMPORT_BODY_BYTES (P6: 8 MiB of rows), and at most 2 such large sends are read at once (web.LargeSends).

On the folded surface, with import_runner set, the lifespan also starts this process's import runner
(import_parts.start), which writes accepted imports in parts, and closes it at shutdown.

Both arms share one lifespan (consent-and-policy.md, decision 25): at start it finishes, in a task of its own, every
account whose delete was marked and stopped, and the app serves at once. A second task starts the clean-up on a timer
while the server runs, traffic or not (security part 2, D32: sweep_timer).

Outside everything, Starlette's own error layer included, RequestId (SpotterApp): every request gets one id of
Spotter's own making, held in calllog.REQUEST_ID while it runs, written on its call-log rows and its log lines,
and sent back as X-Request-Id on every response, a 413 and an unhandled 500 too.
"""

import asyncio
import contextlib
import logging
import secrets
import threading
import time
from pathlib import Path

import anyio.to_thread
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory

from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Mount, Route, Router, request_response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import calllog, config, db, web, weight_store
from app.auth import FetchJson, JwksTokenVerifier, UserinfoClient, fetch_json
from app.config import ROOT, Settings, load_settings
from app.mcp_server import build_server
from app.services import account, common

ALL_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
MAX_BODY_BYTES = 1024 * 1024  # 1 MiB
TOO_LARGE = "That request is larger than Spotter takes (1 MiB)."
# P6: the import page's send on the folded surface takes up to 8 MiB of rows (import_parts.ROWS_BYTES) and 64 KiB of
# form around them; import_file.posted refuses rows past 8 MiB with their size. Every other body keeps 1 MiB.
IMPORT_PATH = web.IMPORT_PATH
IMPORT_BODY_BYTES = web.IMPORT_PART_BYTES
TOO_LARGE_IMPORT = "That import is larger than Spotter takes (8 MiB of rows)."


class RequestId:
    """Gives every request one id, 16 hex characters from secrets, never read from the request. It is held in
    calllog.REQUEST_ID for the length of the request and added to the response's headers as X-Request-Id."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = secrets.token_hex(8)
        held = calllog.REQUEST_ID.set(request_id)

        async def tagged(message: Message) -> None:
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", ()), (b"x-request-id", request_id.encode())]}
            await send(message)

        try:
            await self.app(scope, receive, tagged)
        finally:
            calllog.REQUEST_ID.reset(held)


class SpotterApp(Starlette):
    """Starlette with RequestId outside its whole stack, so the id is on every response: Starlette's own
    ServerErrorMiddleware sits outside every listed middleware, and its 500 would carry none."""

    def build_middleware_stack(self) -> ASGIApp:
        return RequestId(super().build_middleware_stack())


class _BodyTooLarge(Exception):
    """Raised into the app when the streamed body passes the limit, after the 413 has been sent."""


class BodyLimit:
    """Refuses a request body over MAX_BODY_BYTES with a plain 413, before the app reads it.

    A Content-Length over the limit is answered at once and the app never runs. With no length (a chunked
    body), or one that understates, the body is counted as the app receives it: the moment it passes the
    limit, the 413 is sent, the app's own receive raises, and anything the app still tries to send is
    dropped, so the 413 is the only answer. A body cut short there can make the app fail; that failure is
    the refused request's, and is not raised again. If the app had already started its answer, nothing can
    replace it, and the receive simply raises.

    A POST to the import page on the folded surface (P6) takes IMPORT_BODY_BYTES instead, and its 413 names that
    limit; with the rebuild off or in a mixed state it is 1 MiB as everywhere.
    """

    def __init__(self, app: ASGIApp, limit: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.limit = limit

    def _limit_for(self, scope: Scope) -> tuple[int, str]:
        """(the most this request's body may hold, the 413's words for it)."""
        if scope.get("method") == "POST" and scope.get("path") == IMPORT_PATH:
            from app import import_store
            if import_store.folded():
                return IMPORT_BODY_BYTES, TOO_LARGE_IMPORT
        return self.limit, TOO_LARGE

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit, words = self._limit_for(scope)
        declared = _content_length(scope)
        if declared is not None and declared > limit:
            await _too_large(send, words)
            return
        received = 0
        started = refused = False

        async def counted() -> Message:
            nonlocal received, refused
            if refused:  # an app that caught the refusal and reads on hears the client has gone
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    if not started:
                        refused = True
                        await _too_large(send, words)
                    raise _BodyTooLarge
            return message

        async def watched(message: Message) -> None:
            nonlocal started
            if refused:
                return  # the 413 has been sent: the app's own answer goes nowhere
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counted, watched)
        except Exception:
            if not refused:
                raise


def _content_length(scope: Scope) -> int | None:
    """The request's Content-Length as a number, or None when it has none or it is not a number (the server
    refuses a malformed one itself)."""
    for name, value in scope.get("headers") or ():
        if name.lower() == b"content-length":
            text = value.decode("latin-1").strip()
            return int(text) if text.isascii() and text.isdigit() else None
    return None


async def _too_large(send: Send, words: str = TOO_LARGE) -> None:
    body = words.encode("utf-8")
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"text/plain; charset=utf-8"),
                            (b"content-length", str(len(body)).encode()), (b"connection", b"close"),
                            # D15: nosniff and no-store, as on every MCP answer
                            *((k.lower().encode(), v.encode()) for k, v in web.MCP_HEADERS.items())]})
    await send({"type": "http.response.body", "body": body})


class _NoQueryStrings(logging.Filter):
    """Cuts the query string off the server's access-log lines: the sign-in callback's carries a
    one-time code and the state, and no log line may hold either."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) and "?" in args[2]:
            record.args = (*args[:2], args[2].split("?", 1)[0], *args[3:])
        return True


class _RequestIds(logging.Filter):
    """Gives each of Spotter's log lines the request's id, or - outside a request."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = calllog.REQUEST_ID.get() or "-"
        return True


class _NoErrorText(logging.Filter):
    """On the server's error logger: a line about an exception that left the app keeps its own words and gains the
    exception's type and frames (calllog.crash_text), never the exception's message, which can carry stored values
    (security-edge.md, decision 2). A line with no exception is untouched."""

    def filter(self, record: logging.LogRecord) -> bool:
        exc = record.exc_info[1] if isinstance(record.exc_info, tuple) else None
        if isinstance(exc, BaseException):
            record.msg = record.getMessage().rstrip("\n") + "\n" + calllog.crash_text(exc)
            record.args = None
            record.exc_info = None
            record.exc_text = None
        return True


LIBRARY_HANDLER = "spotter"  # the name of the handler Spotter gives the library's logger, so it is added once


def _own_handler() -> logging.StreamHandler:
    """Spotter's own sink: stderr, one line format, each line with its request's id."""
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s [%(request_id)s]: %(message)s"))
    handler.addFilter(_RequestIds())
    return handler


def library_handler() -> logging.Handler | None:
    """The handler Spotter gave the MCP library's logger, or None before the first app. Known by its name, so a
    reload of this module or a test's own handler on the same logger does not add a second. Tests point its
    stream."""
    return next((h for h in logging.getLogger("mcp").handlers if h.get_name() == LIBRARY_HANDLER), None)


def _has_filter(logger: logging.Logger, kind: type) -> bool:
    """True when the logger already holds a filter of this kind, matched by its module and name, not by isinstance:
    a reload of this module makes new classes, and isinstance would miss the old class's filter and add another."""
    return any(type(f).__module__ == kind.__module__ and type(f).__qualname__ == kind.__qualname__
               for f in logger.filters)


def _set_up_logging() -> None:
    """Spotter's own log lines go to stderr through their own handler, added once, each with its request's id.
    INFO lines are written always for the measures the caps are set from (D25: a sign-in state's age at the callback,
    each code exchange's time, a held sign-in's age at box 1, the age of a row a held post found; and the size of each
    USDA reply), which name no address, token, state, email or name; the token and userinfo lines only when
    AUTH_DEBUG is on. Warnings always are. The access log never shows a query string, and the server's error log
    never an exception's message.

    The MCP library's lines (logger mcp and below) go only through a handler of Spotter's own, with the same
    format and _NoErrorText as a handler filter, and never on to the root logger: the library's server runs
    logging.basicConfig on root when it is built, and a line there would keep an exception's message
    (security-edge.md, fix round). Its level stays as build_server sets it."""
    access = logging.getLogger("uvicorn.access")
    if not _has_filter(access, _NoQueryStrings):
        access.addFilter(_NoQueryStrings())
    errors = logging.getLogger("uvicorn.error")
    if not _has_filter(errors, _NoErrorText):
        errors.addFilter(_NoErrorText())
    logger = logging.getLogger("spotter")
    if not logger.handlers:
        logger.addHandler(_own_handler())
        logger.setLevel(logging.INFO)
        logger.propagate = False  # not printed twice when the root logger also has a handler
    library = logging.getLogger("mcp")
    if library_handler() is None:
        handler = _own_handler()
        handler.set_name(LIBRARY_HANDLER)
        handler.addFilter(_NoErrorText())
        library.addHandler(handler)
    library.propagate = False


async def health(request: Request) -> PlainTextResponse:
    return PlainTextResponse("OK", headers=web.MCP_HEADERS)  # D15: nosniff and no-store


MIGRATIONS = ROOT / "migrations"
NOT_READY = "Not ready: "  # then what is not: database, migration, settings or rights
NO_RIGHT = "42501"  # PostgreSQL's insufficient_privilege
_head: list[str] = []  # the code's head revision, once read


class CodeUnread(Exception):
    """The code's own migrations could not be read. Its words are the type of the error, never its text."""


def _named(exc: BaseException) -> str:
    """An error by its type, and the driver's own under it when there is one. Never its text, which can hold an address."""
    under = getattr(exc, "orig", None)
    return type(exc).__name__ + (f" ({type(under).__name__})" if isinstance(under, BaseException) else "")


def _code_head() -> str:
    """The head revision of migrations/, read once and kept. CodeUnread when it cannot be read."""
    if not _head:
        try:
            head = ScriptDirectory(str(MIGRATIONS)).get_current_head()
        except Exception as exc:  # noqa: BLE001 - said by its type
            raise CodeUnread(_named(exc)) from None
        if head is None:
            raise CodeUnread("no revision is there")
        _head.append(head)
    return _head[0]


def _heads(connection) -> tuple[str, ...]:
    """The revisions the database says it is at, or LacksRights when this role may not use the schema that says it."""
    heads = tuple(MigrationContext.configure(connection).get_current_heads())
    if not heads:
        from app import move
        shut = move.shut_schema(connection)
        if shut is not None:
            raise LacksRights(f"missing USAGE on schema {shut}.")
    return heads


def _right_revision(heads: tuple[str, ...]) -> bool:
    """True at the code's head revision, and for a process on the new stores at the one they need as well: a
    migration that weight_store.REVISIONS does not name yet is a migration's fault, not a setting's."""
    chosen = config.get_settings()
    return (heads == (_code_head(),)
            and (not chosen.weight_writer or heads == weight_store.heads_for(chosen)))


class LacksRights(Exception):
    """The database's role lacks something the code needs. Its words name the objects and the rights."""


def _said(missing) -> str:
    """What move.missing_rights found, in one line: each set of rights once, with the objects that lack it."""
    rights: dict[tuple[str, str], list[str]] = {}
    for what, name, right in missing:
        rights.setdefault((what, name), []).append(right)
    objects: dict[tuple[str, str], list[str]] = {}
    for (what, name), lacking in rights.items():
        objects.setdefault((", ".join(lacking), what), []).append(name)
    return "; ".join(f"missing {lacking} on {what} {', '.join(names)}"
                     for (lacking, what), names in objects.items()) + "."


def _database_heads() -> tuple[str, ...]:
    """The one look /ready takes at the database, on one connection: the revisions it says it is at and, at the right
    one, whether the settings fit what has switched (else weight_store.WrongWriter) and, once a store has switched,
    whether the role has the rights the code needs (else LacksRights). Raises when the database cannot be read."""
    with _engine().connect() as connection:
        try:
            heads = _heads(connection)
            if _right_revision(heads):
                switched = weight_store.verify(connection)
                if switched:
                    from app import move
                    missing = move.missing_rights(connection, switched=switched)
                    if missing:
                        raise LacksRights(_said(missing))
            return heads
        except DBAPIError as exc:
            # The role may not read even alembic_version or fitness_writer. PostgreSQL says so itself, and what has
            # switched cannot be known, so the list is of what the new stores need.
            if getattr(exc.orig, "sqlstate", None) != NO_RIGHT:
                raise
            from app import move
            connection.rollback()
            missing = move.missing_rights(connection)
            raise LacksRights(_said(missing) if missing else "PostgreSQL refused a read to this role.") from None


def _readiness() -> tuple[str | None, str | None]:
    """(None, None) when Spotter can serve, else the word for what is not ready and the line for the log: what is wrong
    with the settings or the rights, or the type of the error that stopped the check. A database that reads as another
    revision has no line: the word says it. The settings alone come first, then what _database_heads looks at, in its
    order."""
    problem = config.get_settings().stores_problem
    if problem:
        return "settings", f"{NOT_READY}settings. {problem}"
    try:
        return (None, None) if _right_revision(_database_heads()) else ("migration", None)
    except weight_store.WrongWriter as wrong:
        return "settings", f"{NOT_READY}settings. {wrong}"
    except LacksRights as lacking:
        return "rights", f"{NOT_READY}rights. {lacking}"
    except CodeUnread as unread:
        return "migration", f"The ready check could not read the code's migrations: {unread}."
    except Exception as exc:  # noqa: BLE001 - said by its type
        return "database", f"The ready check could not read the database: {_named(exc)}."


def _no_database() -> str | None:
    """Why there is no database to open, with no value in it, or None: none is set, or it is a SQLite file that is not
    there. Opening that one would make it, empty, and nothing the app runs by itself makes a database. Reads the
    settings and the path's stat only: a database that does not answer is found out by asking it."""
    problem = config.get_settings().database_problem
    if problem:
        return problem
    url = make_url(config.get_settings().database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        return None
    return None if Path(url.database).exists() else "the SQLite file DATABASE_URL names is not there."


def _engine():
    """The database's engine for what only looks: the start's check and /ready."""
    if _no_database():
        raise db.DatabaseNotConfigured(_no_database())
    return db.get_engine()


def _stores_fit(chosen: Settings) -> None:
    """The start's check, else weight_store.WrongWriter: the new stores' settings fit each other and, when a writer is
    set, the database is at the revision the stores need and the settings fit what has switched. With no writer set the
    database is not opened. LacksRights, or the database's own error, when it cannot be asked."""
    if chosen.stores_problem:
        raise weight_store.WrongWriter(chosen.stores_problem)
    if not chosen.weight_writer:
        return
    with _engine().connect() as connection:
        heads, wanted = _heads(connection), weight_store.heads_for(chosen)
        if heads != wanted:
            raise weight_store.WrongWriter(f"The selected storage needs a later revision: {', '.join(wanted)}. The "
                                           f"database is at {', '.join(heads) or 'none'}.")
        weight_store.verify(connection, chosen)


def _may_start(chosen: Settings) -> None:
    """A start stops for one thing: the settings and the database disagree (WrongWriter, _stores_fit). A database that
    could not be asked says nothing of that, so the app starts, one line says why, and /ready says what is missing: a
    process that stopped could answer neither /health nor /ready. No write can reach a store that does not fit once
    the database is back: db.get_engine has weight_store.verify ask again before a connection's first read or write."""
    try:
        _stores_fit(chosen)
    except weight_store.WrongWriter as wrong:
        logging.getLogger("spotter").error("Not starting: %s", wrong)
        raise
    except Exception as exc:  # noqa: BLE001 - said by its type, or by the name of the setting to set
        logging.getLogger("spotter").warning("Started, and the stores could not be checked: %s",
                                             _no_database() or f"{_named(exc)}.")


# How long one /ready answer is held, a cap named before any data (security-edge.md, decision 3): the platform calls
# /ready only during a deploy, so a deploy waits at most this much more. Revisited from the logs.
READY_HOLD_SECONDS = 5


def ready_clock() -> float:
    """The clock of the /ready hold, in seconds. Tests replace it."""
    return time.monotonic()


class ReadyCheck:
    """One app's /ready answer: held for READY_HOLD_SECONDS from when its check ended, a 503 as much as a 200. One
    check runs at a time; a call that comes while it runs waits for it and takes its answer. The check is a task of
    its own, owned by no request: a call whose request is cancelled stops waiting, and the check still ends and holds
    its answer for the others (security-edge.md, fix round). It is started inside a request, so nothing is bound to
    an event loop when the app is built."""

    def __init__(self) -> None:
        self.missing: str | None = None
        self.why: str | None = None  # what the log was last told, so a state that stays is one line and not one a check
        self.at: float | None = None  # when the held answer was read; None: none yet
        self.running: asyncio.Task | None = None

    def held(self) -> bool:
        return self.at is not None and ready_clock() - self.at < READY_HOLD_SECONDS

    async def _check(self) -> None:
        """The one check: reads the database in a worker thread and holds the answer. _readiness never raises."""
        try:
            missing, why = await anyio.to_thread.run_sync(_readiness)
            if why is not None and why != self.why:
                logging.getLogger("spotter").warning("%s", why)
            self.missing, self.why, self.at = missing, why, ready_clock()
        finally:
            self.running = None

    async def answer(self) -> str | None:
        while not self.held():
            if self.running is None or self.running.done():  # a check that ended without its finally starts afresh
                self.running = asyncio.ensure_future(self._check())
            await asyncio.shield(self.running)  # a cancel here stops this call's wait, never the check
        return self.missing


def ready_route(check: ReadyCheck):
    """The /ready endpoint of one app, answering from its own ReadyCheck."""

    async def ready(request: Request) -> PlainTextResponse:
        missing = await check.answer()
        if missing is None:  # D15: nosniff and no-store on both answers
            return PlainTextResponse("OK", headers=web.MCP_HEADERS)
        return PlainTextResponse(NOT_READY + missing, status_code=503, headers=web.MCP_HEADERS)

    return ready


def up_routes(settings: Settings, health_endpoint, ready_endpoint) -> list[Route]:
    """/health and /ready, GET only as before, each answer gaining HSTS on an https site where it set none, as MCP's
    answers do (added 2026-12-09 after the outside scan)."""
    headers = web.mcp_headers_for(settings)
    return [Route(path, web.SecurityHeaders(request_response(endpoint), headers), methods=["GET"])
            for path, endpoint in (("/health", health_endpoint), ("/ready", ready_endpoint))]


def _not_configured(problem: str):
    async def handler(request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "error": "not_configured",
                "message": f"Spotter cannot check sign-ins yet. {problem}",
                "fix": "Set AUTHKIT_DOMAIN (the provider's host) and MCP_RESOURCE_URL (this server's /mcp "
                       "address, exactly as registered with the provider), then restart.",
            },
            status_code=503,
        )

    return handler


def _finish_deletes_if_there(stop: threading.Event) -> dict | None:
    """The start-up retry's thread: account.finish_deletes, unless there is no database, which holds no marked account
    (_may_start has said so)."""
    return None if _no_database() else account.finish_deletes(None, stop)


def _sweep_if_there() -> None:
    """One turn of the clean-up's timer: calllog.start_sweep, unless there is no database to sweep."""
    if not _no_database():
        calllog.start_sweep()


async def finish_deletes_at_start() -> None:
    """The start-up retry (consent-and-policy.md, decision 25): every account whose delete was marked and stopped,
    finished in a worker thread (account.finish_deletes runs the provider's delete with asyncio.run, which needs a
    thread with no loop). Every fault is caught here and logged by its type and frames, never its text: a start
    with no usable database writes one such line. With no database it does nothing (_finish_deletes_if_there).

    Cancelled, it tells the thread to stop before its next account and waits for it: the account in hand ends
    first, so no thread outlives its app and none reaches the provider after it."""
    stop = threading.Event()
    running = asyncio.ensure_future(anyio.to_thread.run_sync(_finish_deletes_if_there, stop))
    try:
        await asyncio.shield(running)
    except asyncio.CancelledError:
        stop.set()
        with contextlib.suppress(Exception):
            await running
        raise
    except Exception as exc:  # noqa: BLE001 - the retry never stops the app
        logging.getLogger("spotter").warning("The delete retry at start failed: %s", calllog.crash_text(exc))


async def sweep_timer() -> None:
    """The clean-up on a timer (security part 2, D32): every calllog.SWEEP_RETRY_MINUTES, calllog.start_sweep in a
    worker thread, which starts a sweep only when a group is due, so an idle server still sweeps, the food caches and
    a stopped delete's daily retry included. It waits first: a start sweeps at its first finished call, as before. A
    fault is logged by its type and frames and the timer goes on. Cancelled at shutdown; a sweep already running ends
    with the process, and the database rolls back its open transaction."""
    while True:
        await asyncio.sleep(calllog.SWEEP_RETRY_MINUTES * 60)
        try:
            await anyio.to_thread.run_sync(_sweep_if_there)
        except Exception as exc:  # noqa: BLE001 - the timer never stops the app
            logging.getLogger("spotter").warning("The clean-up timer: %s", calllog.crash_text(exc))


def lifespan_for(server=None, admission: common.Admission | None = None):
    """The one lifespan of both arms (decision 25). It refuses to start only as _may_start says. It starts the start-up
    retry as a task of its own and yields at once, so start and /ready never wait on the provider; with MCP set up, it
    runs the library's session manager around the yield, as before. The task is held on app.state.delete_retry, and at
    shutdown it is cancelled and awaited (finish_deletes_at_start: the account in hand ends first). The clean-up's
    timer (sweep_timer, security part 2, D32) is a second task, held on app.state.sweep_timer, cancelled and awaited
    at shutdown too. Both start with the app's Admission in their context (common.ADMISSION, security part 2, D1), as
    a call's work has it.

    P6: with import_runner set, the folded surface on (import_store.folded) and a database there (_no_database), the
    import runner is started on its own thread (import_parts.start, with the app's Admission), held on
    app.state.import_runner (None otherwise), and closed at shutdown in a worker thread (Runner.close joins it for up
    to import_parts.JOIN_SECONDS)."""

    @contextlib.asynccontextmanager
    async def lifespan(app):
        from app import import_store
        chosen = config.get_settings()
        await asyncio.to_thread(_may_start, chosen)
        web.clear_exports()  # security part 2, D11: an export file left by a process that stopped mid-send
        held = common.ADMISSION.set(admission)  # each task copies the context as it starts
        try:
            task = asyncio.ensure_future(finish_deletes_at_start())
            timer = asyncio.ensure_future(sweep_timer())
        finally:
            common.ADMISSION.reset(held)
        runner = None
        if chosen.import_runner and import_store.folded() and not _no_database():
            from app.services import import_parts
            runner = import_parts.start(admission)
        app.state.delete_retry, app.state.sweep_timer, app.state.import_runner = task, timer, runner
        try:
            if server is None:
                yield
            else:
                async with server.session_manager.run():  # without this every MCP call hangs
                    yield
        finally:
            timer.cancel()
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await timer
            with contextlib.suppress(asyncio.CancelledError):
                await task
            if runner is not None:
                await anyio.to_thread.run_sync(runner.close)

    return lifespan


def create_app(settings: Settings, fetch: FetchJson = fetch_json) -> Starlette:
    """Build the app. `fetch` is how the server reaches the provider; tests pass their own."""
    config.use_settings(settings)
    _set_up_logging()
    calllog.known_names()  # read once, here, so no call waits for it
    ready = ready_route(ReadyCheck())  # this app's own held answer
    up = up_routes(settings, health, ready)
    # The app's one Admission (security part 2, D1): its call slots from the pool, its overflow and the exports that
    # may run at once (D2), and the pool's own wait.
    admission = common.Admission(
        common.app_slots(settings.db_pool_size, settings.db_max_overflow, web.EXPORTS_AT_ONCE), db.POOL_TIMEOUT,
        gates=web.SignInGates())  # D1: the web's sign-in gates and sign-up book on the same one object
    if not common.person_slots(admission.ceiling)[2]:  # D2: fewer than 3 app slots
        logging.getLogger("spotter").warning(
            "Call slots: the app has %s, fewer than 3: one person's MCP and web slots cannot stay under it",
            admission.ceiling)
    web_problem = web.problem(settings)
    if web_problem is not None:
        logging.getLogger("spotter").warning("Web sign-in disabled: %s", web_problem)

    problem = settings.problem
    if problem is not None:
        logging.getLogger("spotter").warning("MCP endpoint disabled: %s", problem)
        not_configured = _not_configured(problem)
        # What the fallback hands /mcp/... and /.well-known/... to: they answer as they did with no mount at
        # "/", a redirect from /mcp/ to /mcp and a plain 404 for the rest.
        mcp_off = Router(routes=[Route("/mcp", not_configured, methods=ALL_METHODS)])
        built = SpotterApp(routes=[
            *up,
            *web.routes(settings, admission),
            *web.listing_routes(settings),
            Route("/mcp", not_configured, methods=ALL_METHODS),
            Mount("/", app=web.fallback(settings, mcp_off)),
        ], middleware=[Middleware(BodyLimit)], lifespan=lifespan_for(None, admission))
        built.state.admission = admission  # the one Admission, for a look from outside (tests)
        return built

    server = build_server(settings, JwksTokenVerifier(settings, fetch), UserinfoClient(settings, fetch), admission)
    mcp_app = server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,  # every call stands alone
        json_response=True,
        # Off on purpose: with it on, calls through a public address get "421 Invalid Host header".
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    built = SpotterApp(
        routes=[
            *up,
            *web.routes(settings, admission),
            *web.listing_routes(settings),  # /robots.txt and /sitemap.xml
            # Last: the MCP app answers /mcp and the protected-resource metadata under /.well-known/; every
            # other path no route answered gets the 404 page.
            Mount("/", app=web.fallback(settings, mcp_app)),
        ],
        middleware=[Middleware(BodyLimit)],  # inside RequestId (SpotterApp), before any route reads
        lifespan=lifespan_for(server, admission),
    )
    built.state.admission = admission  # the one Admission, for a look from outside (tests)
    return built


app = create_app(load_settings())
