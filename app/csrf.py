"""Cross-site request forgery protection for the web pages, written by hand.

Each session gets one random token. Every POST form carries it in a hidden field named `csrf_token`,
and every non-GET web route compares the field with the session's copy before doing anything else.
A missing or wrong token gets 403. /mcp is not covered: it is called with bearer tokens, not cookies.

A form belongs to the site that drew it (Stage 11, B7 rule 9). The switched stores read a form's fields their own way, so
a page drawn on other stores must not write to them. The token ends with a mark of the writer it was made for (_mark);
with nothing switched there is no writer and no mark, and the token is what it always was. A token of another writer,
or of none, counts as no token: its forms are refused as a wrong token's are, and the next page drawn makes a new one.
The mark is part of the token's own value, so the two never part and the session holds the names it always held. The
rest of the session stays, so nobody is signed out.

    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
"""

import hashlib
import inspect
import re
import secrets
from collections.abc import Awaitable, Callable
from functools import wraps

from starlette.requests import Request
from starlette.responses import Response

from app import weight_store
from app.config import get_settings

FIELD = "csrf_token"
SESSION_KEY = "csrf"
MARK = re.compile(r"\.[0-9a-f]{16}\Z")  # a random part holds no full stop, so only a marked token ends so
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
MAX_PART = 1024 * 1024  # the most one form field holds: Starlette's own default
MAX_PART_SCOPE = "spotter.max_part"  # a route's own most, set in the scope by its gate (web.large_send_gated)

Endpoint = Callable[[Request], Awaitable[Response]]


def _mark() -> str:
    """How a token made here ends: by the writer of the stores this process draws its forms for, one for every switched
    store. Its hash, so any name fits a form. "" before a switch."""
    if not weight_store.active():
        return ""
    return "." + hashlib.sha256(get_settings().weight_writer.encode()).hexdigest()[:16]


def _held(request: Request) -> str | None:
    """The session's token, when it holds one that was made for this site."""
    current = request.session.get(SESSION_KEY)
    if not isinstance(current, str) or not current:
        return None
    marked = MARK.search(current)
    return current if (marked.group() if marked else "") == _mark() else None


def token(request: Request) -> str:
    """This session's token, made on first use, and again on the first page of another site (_held)."""
    current = _held(request)
    if current is None:
        current = secrets.token_urlsafe(32) + _mark()
        request.session[SESSION_KEY] = current
    return current


def same(sent: object, expected: object) -> bool:
    """Constant-time equality for two non-empty strings. Anything else is unequal (never an error)."""
    if not isinstance(sent, str) or not isinstance(expected, str) or not sent or not expected:
        return False
    return secrets.compare_digest(sent.encode("utf-8"), expected.encode("utf-8"))


async def valid(request: Request) -> bool:
    """True when the posted form's token matches this session's. A session that holds no token of this site's (_held: a
    signed-out visitor's, as pages make one only for a signed-in person and at the sign-in callback, or one whose token
    another site made) is refused before the body is read, so a stranger's POST is never parsed (security-edge.md,
    decision 4). A field may hold up to MAX_PART bytes (Starlette's own 1 MiB), or what the route's gate set in the
    scope (MAX_PART_SCOPE: the import page's send, P6)."""
    if "session" not in request.scope:
        return False
    expected = _held(request)
    if expected is None:
        return False
    most = request.scope.get(MAX_PART_SCOPE, MAX_PART)
    form = await request.form(max_part_size=most)  # Starlette keeps the parsed form on the request for the endpoint
    return same(form.get(FIELD), expected)


def protect(endpoint: Endpoint, refuse: Callable[[Request], Response | Awaitable[Response]]) -> Endpoint:
    """Wrap a web endpoint so every non-GET request is checked first; `refuse` builds the 403. It may be
    async, so it can look the person up first."""

    @wraps(endpoint)
    async def checked(request: Request) -> Response:
        try:
            if request.method not in SAFE_METHODS and not await valid(request):
                refused = refuse(request)
                return await refused if inspect.isawaitable(refused) else refused
            return await endpoint(request)
        finally:
            # The form valid parsed stays on the request, and Starlette never closes it: a file part's
            # SpooledTemporaryFile (on disk past 1 MiB) would stay open until collected, on a refusal above all,
            # where no endpoint reads it. Closed here once the endpoint has answered; no response reads the form.
            await request.close()

    return checked
