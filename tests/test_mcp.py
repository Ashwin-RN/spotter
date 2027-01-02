"""The assembled app through its real endpoints: /health, /mcp, the metadata route, then the seven
functions and two resources of stage 2 (stage 1 contract items 1 to 4, 6, 9 to 13, 15; stage 2's MCP surface)."""

import asyncio
import contextlib
import itertools
import json
import logging
import re
import threading
import time
from datetime import date, timedelta
from typing import Any
from unittest import mock

import jwt
import pytest
from mcp.server.mcpserver import MCPServer
from sqlalchemy import func, select
from starlette.testclient import TestClient

from tests.conftest import account_id_of, told
from app import agent_text, config, db, guide, links, log_shape, mcp_schemas, mcp_server, services, weight_store
from app.config import Settings
from app.log_shape import LOG_FUNCTIONS
from app.main import create_app
from app.mcp_schemas import LOG_ARGUMENTS, RESULTS
from app.mcp_server import REQUIRED_SCOPES, SCOPES
from app.models import CallLog, User
from tests.live import Bodyweight, LiftSession, revision_of

from .conftest import (
    DOMAIN, HEADERS, ISSUER, OTHER_KEY, RESOURCE, SIGNING_KEY, TEST_DIR, claims, rpc, settings, sign, whoami,
)
from .test_auth import hs256_with_public_key, unsigned
from .test_docs import NUMBER

pytestmark = pytest.mark.usefixtures("older_entries")  # 2026-12-28, undo that: what is deleted here is no fresh log

METADATA_PATH = "/.well-known/oauth-protected-resource/mcp"
CAN_AND_CANT = agent_text.CAN_AND_CANT
SCOPE_PARAM = re.compile(r'(?:^Bearer |, )scope=')  # an RFC 6750 scope= parameter, not "insufficient_scope"


# ---------------------------------------------------------------- item 1: health

def test_health_needs_no_sign_in(http, provider):
    r = http.get("/health")
    assert r.status_code == 200 and r.text == "OK"
    assert provider.calls == []  # touches nothing else


# ---------------------------------------------------------------- items 2 to 4: finding the sign-in

def test_no_token_gets_401_pointing_at_the_metadata(http):
    r = rpc(http, "initialize")
    assert r.status_code == 401
    header = r.headers["www-authenticate"]
    assert header.startswith("Bearer ")
    assert re.search(r'resource_metadata="([^"]+)"', header).group(1) == \
        "https://spotter.example.app" + METADATA_PATH


def test_the_metadata_names_this_resource_and_the_provider(http):
    r = http.get(METADATA_PATH)
    assert r.status_code == 200
    body = r.json()
    assert body["resource"] == RESOURCE  # character for character
    assert body["authorization_servers"] == [ISSUER]
    assert '"resource":"https://spotter.example.app/mcp"' in r.text


def test_the_metadata_advertises_the_four_scopes(http):
    assert SCOPES == ["openid", "profile", "email", "offline_access"]
    assert http.get(METADATA_PATH).json()["scopes_supported"] == SCOPES


def test_the_401_does_not_name_scopes_of_its_own(http):
    header = rpc(http, "initialize").headers["www-authenticate"]
    assert SCOPE_PARAM.search(header) is None  # so a client asks for scopes_supported: all four


def test_a_trailing_slash_resource_is_published_as_written(make_client):
    client = make_client(mcp_resource_url=RESOURCE + "/")
    header = rpc(client, "initialize").headers["www-authenticate"]
    url = re.search(r'resource_metadata="([^"]+)"', header).group(1)
    assert url == "https://spotter.example.app" + METADATA_PATH + "/"
    body = client.get(METADATA_PATH + "/").json()
    assert body["resource"] == RESOURCE + "/" and body["scopes_supported"] == SCOPES


# ---------------------------------------------------------------- scopes

@pytest.mark.parametrize("scope", ["profile email offline_access", "", None],
                         ids=["no openid", "empty scope", "no scope claim"])
def test_a_token_without_openid_gets_403_pointing_at_the_metadata(http, scope):
    r = rpc(http, "tools/call", {"name": "whoami", "arguments": {}}, token=sign(claims(scope=scope)))
    assert r.status_code == 403
    header = r.headers["www-authenticate"]
    assert 'error="insufficient_scope"' in header
    assert f'resource_metadata="https://spotter.example.app{METADATA_PATH}"' in header
    assert SCOPE_PARAM.search(header) is None
    assert r.json()["error"] == "insufficient_scope"


def test_a_token_with_the_four_scopes_gets_through(http):
    assert whoami(http, sign(claims(scope="email offline_access openid profile")))["email"] == "asha@example.com"


def test_only_openid_is_required(http):
    assert REQUIRED_SCOPES == ["openid"]
    assert whoami(http, sign(claims(scope="openid")))["email"] == "asha@example.com"


def test_forged_host_headers_do_not_change_the_resource(http):
    forged = {"Host": "evil.example", "X-Forwarded-Host": "evil.example", "X-Forwarded-Proto": "http"}
    body = http.get(METADATA_PATH, headers=forged).json()
    assert body["resource"] == RESOURCE and body["authorization_servers"] == [ISSUER]
    header = http.post("/mcp", headers={**HEADERS, **forged}, json={}).headers["www-authenticate"]
    assert "evil.example" not in header and "https://spotter.example.app" + METADATA_PATH in header


# ---------------------------------------------------------------- item 6: refused at the endpoint

@pytest.mark.parametrize("token", [
    sign(claims(aud="https://other.example/mcp")),
    sign(claims(iss="https://evil.authkit.app")),
    sign(claims(exp=int(time.time()) - 60, iat=int(time.time()) - 3600)),
    sign(claims(exp=int(time.time()) - 10, iat=int(time.time()) - 3600)),  # inside the iat skew, still refused
    sign(key=OTHER_KEY, kid="key-1"),
    unsigned({"alg": "none", "typ": "JWT", "kid": SIGNING_KEY.kid}, claims()),
    jwt.encode(claims(), "a-shared-secret-long-enough-for-hs256-32b", algorithm="HS256",
               headers={"kid": SIGNING_KEY.kid}),
    hs256_with_public_key(),
    sign(claims(sub="")),
    sign(claims(exp=str(int(time.time()) + 600))),
    "not-a-jwt",
], ids=["another audience", "another issuer", "expired", "expired seconds ago", "bad signature", "alg none",
        "HS256 with a shared secret", "HS256 with the public key as secret", "empty subject", "exp as a string",
        "not a JWT"])
def test_bad_tokens_get_401(http, token):
    r = rpc(http, "tools/call", {"name": "whoami", "arguments": {}}, token=token)
    assert r.status_code == 401
    assert "resource_metadata=" in r.headers["www-authenticate"]


# ---------------------------------------------------------------- items 9 to 11: whoami

def test_whoami_names_the_person_from_the_token(http, provider):
    payload = claims(email="asha@example.com", name="Asha Test")
    who = whoami(http, sign(payload))
    assert one_user().subject == "user_01TEST"
    assert (who["email"], who["name"]) == ("asha@example.com", "Asha Test")
    assert provider.count("/oauth2/userinfo") == 0  # the token said it all


def test_whoami_asks_userinfo_when_the_token_does_not_say(http, provider):
    token = sign()
    who = whoami(http, token)
    assert (who["email"], who["name"]) == ("asha@example.com", "Asha Test")
    sent = [h for u, h in zip(provider.calls, provider.sent_headers) if h]
    assert sent == [{"Authorization": f"Bearer {token}"}]
    assert [u for u, h in zip(provider.calls, provider.sent_headers) if h] == [f"{ISSUER}/oauth2/userinfo"]


def test_whoami_gives_nulls_when_userinfo_fails(http, provider):
    provider.userinfo = OSError("down")
    who = whoami(http, sign())
    assert who["email"] is None and who["name"] is None


def test_whoami_never_sends_the_token_to_another_host(http, provider):
    provider.openid["userinfo_endpoint"] = "https://evil.example/userinfo"
    who = whoami(http, sign())
    assert who["email"] is None and who["name"] is None
    assert all(not h for h in provider.sent_headers)


# ---------------------------------------------------------------- item 12: failing closed

UNCONFIGURED = [
    Settings(None, None),
    Settings(DOMAIN, None),
    Settings(None, RESOURCE),
    Settings("https://" + DOMAIN, RESOURCE),
]


@pytest.mark.parametrize("settings", UNCONFIGURED, ids=["both missing", "no resource", "no domain", "bad domain"])
def test_without_settings_the_app_starts_and_mcp_is_503(settings, provider):
    with TestClient(create_app(settings, fetch=provider.fetch)) as client:
        assert client.get("/health").text == "OK"
        for token in (None, sign()):
            r = rpc(client, "tools/call", {"name": "whoami", "arguments": {}}, token=token)
            assert r.status_code == 503
            assert set(r.json()) == {"error", "message", "fix"}
        assert client.get("/mcp").status_code == 503
        assert client.get(METADATA_PATH).status_code == 404
    assert provider.calls == []  # no token was even looked at


def test_the_module_app_builds_from_the_environment(monkeypatch):
    import importlib

    import app.main

    monkeypatch.delenv("AUTHKIT_DOMAIN", raising=False)
    monkeypatch.delenv("MCP_RESOURCE_URL", raising=False)
    module = importlib.reload(app.main)
    try:
        client = TestClient(module.app)
        assert client.get("/health").status_code == 200 and client.post("/mcp").status_code == 503
    finally:
        importlib.reload(app.main)


# ---------------------------------------------------------------- item 13: logs

def test_a_verified_debug_call_never_logs_the_token(make_client, logs):
    client = make_client(auth_debug=True)
    token = sign()
    whoami(client, token)
    rpc(client, "tools/call", {"name": "whoami", "arguments": {}}, token=token + "x")  # a refused one too
    text = logs.text
    assert "token verified" in text  # debug was on
    assert token not in text
    assert token.split(".")[2] not in text  # not even the signature
    assert "Bearer " not in text and "authorization" not in text.lower()


# ---------------------------------------------------------------- item 15: transport

def test_calls_are_stateless_and_answered_in_json(http):
    token = sign()
    init = rpc(http, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "test", "version": "0"}}, token=token)
    assert init.status_code == 200
    assert init.headers["content-type"].startswith("application/json")
    assert "mcp-session-id" not in init.headers
    assert init.json()["result"]["serverInfo"]["name"] == "Spotter"
    # A call with no initialize and no session id stands alone.
    assert whoami(http, token)["email"] == "asha@example.com"


# icon-addresses.md: the server's icons and website, on the configured site's origin, the PNG first.
SITE_IDENTITY = {"websiteUrl": "https://spotter.example.app", "icons": [
    {"src": "https://spotter.example.app/static/apple-touch-icon.png", "mimeType": "image/png", "sizes": ["180x180"]},
    {"src": "https://spotter.example.app/static/favicon.svg", "mimeType": "image/svg+xml", "sizes": ["any"]}]}


@pytest.mark.parametrize("version", ["2025-06-18", "2025-11-25"])
def test_the_server_declares_its_icons_and_website(http, version):
    init = rpc(http, "initialize", {"protocolVersion": version, "capabilities": {},
                                    "clientInfo": {"name": "test", "version": "0"}}, token=sign())
    info = init.json()["result"]["serverInfo"]
    assert {key: info.get(key) for key in SITE_IDENTITY} == SITE_IDENTITY


def test_the_icons_follow_the_configured_origin_never_a_request_s_host(make_client):
    client = make_client(mcp_resource_url="https://other.example/mcp")
    forged = {**HEADERS, "Authorization": f"Bearer {sign(claims(aud='https://other.example/mcp'))}",
              "Host": "evil.example", "X-Forwarded-Host": "evil.example"}
    body = client.post("/mcp", headers=forged, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}}).json()
    info = body["result"]["serverInfo"]
    assert info["websiteUrl"] == "https://other.example"
    assert [icon["src"] for icon in info["icons"]] == ["https://other.example/static/apple-touch-icon.png",
                                                      "https://other.example/static/favicon.svg"]


def test_without_a_site_origin_the_server_declares_no_icons_and_no_website():
    assert mcp_server.site_identity(None) == {}
    assert Settings(DOMAIN, None).site_origin is None  # the origin this case stands for
    built = mcp_server.site_identity("https://spotter.example.app")
    assert built["website_url"] == SITE_IDENTITY["websiteUrl"]
    assert [icon.model_dump(by_alias=True, exclude_none=True) for icon in built["icons"]] == SITE_IDENTITY["icons"]


def test_spotter_logs_through_its_own_handler_added_once(provider):
    create_app(Settings(None, None), fetch=provider.fetch)
    create_app(Settings(None, None), fetch=provider.fetch)
    logger = logging.getLogger("spotter")
    own = [h for h in logger.handlers if type(h) is logging.StreamHandler]
    assert len(own) == 1
    assert logger.level == logging.INFO and logger.propagate is False


# ================================================================ stage 2: the seven functions

# Every function anyone but the owner can call, in the order registered. The five log functions log and guide took
# the place of (log-and-guide.md) are no longer registered (deploy 2, L6): a call of one by name is the unknown
# function. Their services stay, and log reaches them (app.log_shape.LOG_FUNCTIONS).
CALLABLE = ["whoami", "list_exercises",
            "log", "guide",  # log-and-guide.md: right after list_exercises, where log_lifts stood in the list
            "set_goal", "get_progress", "update_settings",
            "get_log", "edit_entry", "restore_entry", "delete_entry",
            "find_food", "save_food", "get_trends", "get_goals", "import_entries",
            "send_feedback",  # feedback.md decision 2: the twentieth, after the nineteen
            "save_routine", "get_routines",  # routines.md R10: after send_feedback
            "what_is_logged", "get_data"]  # data-on-request.md: after get_routines
# routines-and-programs.md, the note of 2026-11-23: save_program right after save_routine, the two writes together
CALLABLE.insert(CALLABLE.index("save_routine") + 1, "save_program")
CALLABLE.insert(CALLABLE.index("send_feedback"), "set_look")  # its look: the first after the import, before send_feedback
# What everyone's list publishes: every callable function.
FUNCTIONS = list(CALLABLE)
# The functions that each run one service of their own name: all but log and guide, whose work is the kind's own
# step and guide's answers (tests/test_log_and_guide.py).
OWN_SERVICE = [name for name in CALLABLE if name not in ("log", "guide")]
# Every service a call reaches, so spy_on_services replaces each: those, and the five's, which log reaches.
SERVED = [*OWN_SERVICE, *LOG_FUNCTIONS]
READS = {"whoami", "list_exercises", "guide", "get_progress", "get_log", "find_food", "get_trends", "get_goals",
         "get_routines", "what_is_logged", "get_data", "get_figures"}
# What the server registers: those, and get_figures after them (docs/rebirth.md, Stage 10 and Stage 11). FUNCTIONS stays
# the 22 of mcp_server.NEEDS; tests/test_calls_surface.py holds get_figures itself.
REGISTERED = [*FUNCTIONS, "get_figures"]
# What the site lists, in the order of the list (first-time-set-up.md, the note of 2026-12-27): 20 of them, two under a
# newer name. The three that left the list, and the two older names, still answer (tests/test_short_list.py).
LISTED = ["write_log", "read_log", "get_data", "what_is_logged", "get_figures", "set_goal", "save_routine",
          "save_program", "get_routines", "find_food", "save_food", "list_exercises", "edit_entry", "delete_entry",
          "restore_entry", "import_entries", "whoami", "update_settings", "set_look", "guide", "send_feedback"]
NAMED_AGAIN = {"write_log": "log", "read_log": "get_log"}  # {the name in the list: the name it is registered under}
READ_HINTS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
WRITE_HINTS = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}
SETTING_HINTS = {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False}
# Was {"update_settings", "save_food", "import_entries"}: the import is a write, as the log functions are.
# idempotent: the same call twice ends in the same state
SETTINGS = {"update_settings", "save_food", "save_routine", "save_program", "set_look"}
DELETE_HINTS = {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": False}
DELETES = {"delete_entry", "edit_entry", "restore_entry", "set_goal", "send_feedback"}


def wire_fields(model) -> set[str]:
    """A result model's top-level keys as they appear in a result (get_log's `from` is an alias)."""
    return {field.alias or name for name, field in model.model_fields.items()}


def compact(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def call(client: TestClient, token: str, name: str, arguments: dict | None = None) -> dict:
    """The raw tools/call result: content, structuredContent, isError."""
    r = rpc(client, "tools/call", {"name": name, "arguments": arguments or {}}, token=token)
    assert r.status_code == 200, r.text
    return r.json()["result"]


def ok(client: TestClient, token: str, name: str, arguments: dict | None = None) -> dict:
    result = call(client, token, name, arguments)
    assert result["isError"] is False, result
    return result["structuredContent"]


def failed(client: TestClient, token: str, name: str, arguments: dict | None = None) -> dict:
    result = call(client, token, name, arguments)
    assert result["isError"] is True, result
    return result["structuredContent"]


def tool_list(client: TestClient, token: str) -> list[dict]:
    return rpc(client, "tools/list", token=token).json()["result"]["tools"]


def registered_tools(client: TestClient) -> dict[str, dict]:
    """Every registered function's entry by name, in order, as tools/list publishes it, a function the list leaves out
    too: one tools/list of the client's own server, with SpotterServer's filter set aside for it, so the entries are
    the library's own, read from the server's tool manager (log-and-guide.md, L0)."""
    async def every(server):
        return await MCPServer.list_tools(server)

    with mock.patch.object(mcp_server.SpotterServer, "list_tools", every):
        tools = tool_list(client, sign())
    return {tool["name"]: tool for tool in tools}


@pytest.fixture
def zoneless(make_user) -> User:
    """The default token's person, before any time zone is known."""
    return make_user(subject="user_01TEST", time_zone=None)


def one_user() -> User:
    with db.session_scope() as session:
        rows = session.scalars(select(User)).all()
    assert len(rows) == 1
    return rows[0]


def sessions_logged() -> int:
    with db.session_scope() as session:
        return session.scalar(select(func.count()).select_from(LiftSession))


def squat(weight: float, reps: int = 5, sets: int = 3) -> list[dict]:
    return [{"exercise": "Back Squat", "weight_kg": weight, "reps": reps} for _ in range(sets)]


def squat_parts(weight: float, reps: int = 5, sets: int = 3) -> list[dict]:
    """The same sets as log's parts, one part a set (log-and-guide.md)."""
    return [{"movement": "Back Squat", "weight_kg": weight, "reps": reps} for _ in range(sets)]


def as_it_is(kind: str, entry_id: int, **more) -> dict:
    """The arguments of an edit, a delete or a restore of this entry, with its revision as it stands."""
    return {"kind": kind, "entry_id": entry_id, "revision": revision_of(kind, entry_id), **more}


@contextlib.contextmanager
def models_held():
    """The result model the wrapper held each call to, in the order of the calls: the site's are built with the server
    (mcp_server.build_server), so no table names them."""
    held: list[type] = []
    whole_call = mcp_server.Wrapper._call

    def noting(wrapper, function, model, *rest):
        held.append(model)
        return whole_call(wrapper, function, model, *rest)

    with mock.patch.object(mcp_server.Wrapper, "_call", noting):
        yield held


def every_result(client: TestClient, token: str) -> dict[str, list[tuple[dict, type]]]:
    """One of every result shape each function has, through MCP, each with the model the wrapper held it to."""
    with models_held() as held:
        return _every_result(client, token, held)


def _every_result(client: TestClient, token: str, held: list[type]) -> dict[str, list[tuple[dict, type]]]:
    # log's answers are its kinds' own, kept under the kind's function, whose result model they are held to.
    seen: dict[str, list[tuple[dict, type]]] = {name: [] for name in [*CALLABLE, *LOG_FUNCTIONS] if name != "log"}

    def keep(name: str, arguments: dict | None = None, as_token: str = token, into: str | None = None) -> dict:
        """into: the result model's row a log answer is kept under, its kind's function's (log has none)."""
        result = call(client, as_token, name, arguments)
        assert result["isError"] is False, result
        assert [c["type"] for c in result["content"]] == ["text"]
        assert result["content"][0]["text"] == compact(result["structuredContent"])  # the same dict, as JSON
        seen[into or name].append((result["structuredContent"], held[-1]))
        return result["structuredContent"]

    who = keep("whoami")  # no time zone yet: carries time_zone_note
    keep("update_settings", dict.fromkeys(("towards", "next_step", "detail"), None) | {"missed": "briefly"})  # settled: offer
    keep("update_settings", {"time_zone": "UTC"})  # and nothing is logged before one is set
    today = date.fromisoformat(who["today"])
    keep("what_is_logged")  # data-on-request.md: nothing logged, its note
    keep("get_data", {"area": "food"})  # empty rows, its note and range_note
    keep("get_trends")  # nothing logged: every block that can be null is null
    keep("get_goals")  # no goals
    keep("list_exercises")
    keep("list_exercises", {"kind": "lift", "category": "push"})
    keep("get_progress")  # nothing logged: note
    keep("get_progress", {"exercise": "Back Squat"})  # nothing logged: note
    keep("log", {"kind": "cardio", "parts": [{"movement": "Treadmill Walk", "minutes": 30}]},
         into="log_cardio")  # no weigh-in yet: no estimate, a note
    keep("find_food", {"query": "dal"})  # nothing saved or logged; USDA off: usda null and a note
    two = {"kind": "food", "details": {"entries": [
        {"description": "2 rotis", "kcal": 240, "estimated": True, "portion": "2"},
        {"description": "Dal", "kcal": 180, "estimated": True, "portion": "a bowl"}]}}
    estimate = keep("log", two, into="log_food")  # note
    keep("log", two, into="log_food")  # duplicate
    # macros-and-asking.md: an entry with its macros, so the day's macros block is filled, and one without
    keep("log", {"kind": "food", "details": {"entries": [
        {"description": "Chicken wrap", "kcal": 520, "protein_g": 32, "carbs_g": 48, "fat_g": 18,
         "macros_estimated": False}, {"description": "Tea", "kcal": 40}]}}, into="log_food")
    for days_ago, weight in ((21, 100), (14, 102.5), (7, 105)):
        keep("log", {"kind": "lifts", "parts": squat_parts(weight),
                     "date": (today - timedelta(days=days_ago)).isoformat()}, into="log_lifts")
    sets = squat_parts(110) + [{"movement": "Bench Press", "weight_kg": 60, "reps": 8}]
    keep("log", {"kind": "lifts", "parts": sets, "notes": "Felt strong"}, into="log_lifts")  # new bests
    # an add to today's session (gym-logging.md)
    keep("log", {"kind": "lifts", "parts": sets, "notes": "Felt strong"}, into="log_lifts")
    keep("log", {"kind": "bodyweight", "details": {"kg": 82}, "date": (today - timedelta(days=30)).isoformat()},
         into="log_bodyweight")
    keep("log", {"kind": "bodyweight", "details": {"kg": 80.4}}, into="log_bodyweight")
    keep("log", {"kind": "bodyweight", "details": {"kg": 80.4}}, into="log_bodyweight")  # duplicate: note
    keep("log", {"kind": "bodyweight", "details": {"kg": 80.1}}, into="log_bodyweight")  # a second of the day
    target_date = (today + timedelta(days=60)).isoformat()
    lift_goal = keep("set_goal", {"kind": "lift", "exercise": "Back Squat", "target_value": 140,
                                  "target_date": target_date, "text": "A big squat"})
    keep("set_goal", {"kind": "bodyweight", "target_value": 76, "target_date": target_date})
    keep("get_progress", {"exercise": "Back Squat"})
    keep("get_progress")
    keep("update_settings", {"towards": [f"goal:{lift_goal['id']}"]})  # first-chat.md A3: what comes first
    keep("set_goal", {"goal_id": lift_goal["id"], "status": "hit"})  # closed: note
    keep("update_settings", {"time_zone": "Asia/Kolkata"})  # changed
    keep("update_settings", {"time_zone": "Asia/Kolkata"})  # already set: nothing changed
    keep("whoami")  # a zone is set: no note; a question answered: wants
    first = keep("log", {"kind": "measurement", "details": {"kind": "waist", "value": 84}}, into="log_measurement")
    keep("log", {"kind": "measurement", "details": {"kind": "waist", "value": 84}},
         into="log_measurement")  # duplicate: note
    services.delete_entry(account_id_of(token), "measurement", first["id"], "web")  # a log takes no place: the first goes
    second = keep("log", {"kind": "measurement", "details": {"kind": "Waist", "value": 83.5}}, into="log_measurement")
    keep("get_log")
    log = keep("get_log", {"days": 14})
    session_id = next(s["id"] for day in log["days"] for s in day["sessions"])
    keep("edit_entry", as_it_is("lift_session", session_id, notes="Edited"))  # a session: note
    keep("edit_entry", as_it_is("measurement", second["id"], value=83))
    undo = {"kind": "measurement", "entry_id": second["id"], "undo_edit": True}
    keep("restore_entry", as_it_is(**undo))  # the edit undone: undone, before, summary
    keep("restore_entry", as_it_is(**undo))  # the same undo again: duplicate, and its note
    set_switch(account_id_of(token), "log_delete")
    assert "error" not in services.set_delete_in_chat(account_id_of(token), "chat")  # 2026-12-15, delete by link
    preview = keep("delete_entry", as_it_is("measurement", second["id"]))  # switch: a preview first
    keep("delete_entry", as_it_is("measurement", second["id"], confirm=preview["confirm"]))
    keep("restore_entry", as_it_is("measurement", second["id"]))  # nothing in its place
    keep("restore_entry", as_it_is("measurement", first["id"]))  # swaps: replaced and note
    roti = keep("save_food", {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120})  # created
    keep("save_food", {"name": "roti", "serving_label": "1 roti", "kcal_per_serving": 110, "grams_per_serving": 40})
    keep("save_food", {"name": "Usual lunch", "items": [{"saved_food_id": roti["id"], "servings": 2},
                                                        {"description": "Dal", "kcal": 180, "protein_g": 9}]})  # a meal
    keep("find_food", {"query": "roti"})  # a saved hit and a recent entry
    keep("update_settings", {"calorie_target_kcal": 2200, "target_cardio_minutes_per_week": 150,
                             "add_back_exercise_kcal": True})  # a target: remaining and net are numbers
    keep("set_goal", {"amount_of": "steps", "target_value": 10000})  # an amount for each day: amount (one-way-in.md)
    keep("whoami")  # with an amount to keep to: amounts
    keep("what_is_logged")  # and here
    keep("get_data", {"area": "food", "limit": 1})  # and here
    keep("log", {"kind": "food", "details": {"entries": [{"description": "Roti", "saved_food_id": roti["id"],
                                                          "servings": 2, "meal": "Dinner"}]}}, into="log_food")
    cardio = keep("log", {"kind": "cardio", "parts": [{"movement": "Treadmill Run", "minutes": 25, "distance_km": 4.5}],
                          "details": {"machine_kcal": 280}, "notes": "Intervals"},
                  into="log_cardio")  # an estimate and a pace
    keep("edit_entry", as_it_is("food_entry", estimate["ids"][1], kcal=150))  # becomes you_said
    keep("edit_entry", as_it_is("cardio_entry", cardio["id"], minutes=30))  # re-estimated
    keep("get_log", {"days": 14})
    keep("get_progress", {"exercise": "Treadmill Run"})  # a cardio activity
    keep("get_trends")  # weigh-ins 30 days apart and food: a rate and calories, no maintenance yet
    keep("get_goals")
    keep("get_goals", {"include_closed": True})  # the squat goal marked hit
    # A second person with four weeks of everything (evals/four_weeks.py): every read, full.
    from evals.four_weeks import four_weeks
    full_token = sign(claims(sub="user_01FULL", email="full@example.com", name="Full"))
    whoami(client, full_token)
    full_account = account_id_of(full_token)
    added = four_weeks(full_account)
    assert "error" not in added, added
    for name in ("get_log", "get_progress", "get_trends", "get_goals"):
        keep(name, as_token=full_token)
    keep("what_is_logged", as_token=full_token)  # names and goals (data-on-request.md)
    keep("get_data", {"area": "lift_sets", "filters": {"exercise": "Back Squat"},
                      "totals": {"estimated_max_kg": ["max"]}}, as_token=full_token)  # goals and totals
    keep("get_data", {"area": "food", "limit": 1}, as_token=full_token)  # more
    # One of its goals dropped: the closed list then holds it.
    full_goal = seen["get_goals"][-1][0]["goals"][0]["goal_id"]
    keep("set_goal", {"goal_id": full_goal, "status": "dropped"}, as_token=full_token)
    keep("get_goals", {"include_closed": True}, as_token=full_token)
    # A third person with one weigh-in: get_trends has no rate, and its note says why.
    one_token = sign(claims(sub="user_01ONE", email="one@example.com", name="One"))
    keep("log", {"kind": "bodyweight", "details": {"kg": 80}}, as_token=one_token, into="log_bodyweight")
    keep("get_trends", as_token=one_token)
    trends = seen["get_trends"][-1][0]
    assert trends["note"] and trends["bodyweight"]["rate_per_week"] is None
    keep("send_feedback", {"text": "The chart is confusing.", "topic": "pages"})  # saved (feedback.md decision 2)
    keep("send_feedback", {"text": "The chart is confusing.", "topic": "pages"})  # the same note again: duplicate
    keep("set_look", {"own": {"letters": "serif"}})  # an example of a look in their own words: nothing is kept (own-look.md)
    keep("get_routines")  # none saved: the note (routines.md)
    push = {"name": "Push day", "lifts": [{"exercise": "Bench Press", "sets": 3, "reps": 8, "weight_kg": 60},
                                          {"exercise": "Dip", "sets": 3, "reps": 10}]}
    keep("save_routine", push)  # created
    keep("save_routine", push)  # the same again: nothing changed
    keep("get_routines")  # one: Bench Press from today's session, Dip with no weight at all
    ppl = {"name": "PPL", "blocks": [{"weeks": 4, "days": [{"weekday": "monday", "routine": "Push day"}]}]}
    keep("save_program", ppl)  # created (routines-and-programs.md)
    keep("save_program", ppl)  # the same again: nothing changed
    keep("get_routines")  # with the program
    # A fourth person, who never chose units, says pounds and miles (units.md R7): each write carries units_note,
    # and a delete's preview its summary.
    lb_token = sign(claims(sub="user_01POUNDS", email="pounds@example.com", name="Pounds"))
    whoami(client, lb_token)
    keep("log", {"kind": "lifts", "parts": [{"movement": "Bench Press", "weight_lb": 225, "reps": 5}]},
         as_token=lb_token, into="log_lifts")
    # A pair total above that bench: hand_check (exercise-list.md R13), on an add to the day's session.
    keep("log", {"kind": "lifts", "parts": [{"movement": "Dumbbell Bench Press", "weight_lb": 120, "reps": 8}]},
         as_token=lb_token, into="log_lifts")
    weighed = keep("log", {"kind": "bodyweight", "details": {"lb": 185}}, as_token=lb_token, into="log_bodyweight")
    keep("log", {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 27, "distance_mi": 3}]},
         as_token=lb_token, into="log_cardio")
    keep("edit_entry", as_it_is("bodyweight", weighed["id"], lb=184), as_token=lb_token)
    keep("set_goal", {"kind": "bodyweight", "target_value": 175, "weight_unit": "lb",
                      "target_date": (today + timedelta(days=60)).isoformat()}, as_token=lb_token)
    keep("save_routine", {"name": "Pull day", "lifts": [{"exercise": "Barbell Row", "sets": 3, "reps": 8,
                                                         "weight_lb": 135}]}, as_token=lb_token)
    keep("delete_entry", as_it_is("bodyweight", weighed["id"]), as_token=lb_token)
    for word in ("Lisbon work", "Lisbon rest"):  # notebook.md, E: two fit, so each is listed, then one, which is dropped
        assert "error" not in call(client, lb_token, "log", {"kind": "event", "details": {"about": "away", "word": word}})[
            "structuredContent"]
    assert len(keep("delete_entry", {"about": "Lisbon"}, as_token=lb_token)["matches"]) == 2
    assert keep("delete_entry", {"about": "Lisbon rest"}, as_token=lb_token)["deleted"] is True
    # log and guide (log-and-guide.md), for a fifth person: each kind through log, its answer held to its kind's
    # model; guide's topic log, a kind with parts and measurement's note, so every GuideResult field is used.
    log_token = sign(claims(sub="user_01LOG", email="log@example.com", name="Log"))
    keep("guide", {"topic": "log"}, as_token=log_token)
    keep("guide", {"topic": "lifts"}, as_token=log_token)
    keep("guide", {"kind": "measurement"}, as_token=log_token)
    keep("log", {"kind": "lifts", "parts": [{"movement": "Back Squat", "weight_kg": 100, "reps": 5}]},
         as_token=log_token, into="log_lifts")
    keep("log", {"kind": "bodyweight", "details": {"kg": 80}}, as_token=log_token, into="log_bodyweight")
    keep("log", {"kind": "waist", "details": {"value": 84}}, as_token=log_token, into="log_measurement")
    keep("log", {"kind": "food", "details": {"entries": [{"description": "Dal", "kcal": 180}]}}, as_token=log_token,
         into="log_food")
    keep("log", {"kind": "cardio", "parts": [{"movement": "Outdoor Walk", "minutes": 30}]}, as_token=log_token,
         into="log_cardio")
    # import_entries, last, so no read above sees its rows: a preview, the real run, the same rows again, and a
    # run whose every row fails (no date passed: from, to and the day link are null or absent).
    def bring(sent: dict) -> None:
        """The rows shown, dry_run left out, then written with the token the preview gave."""
        keep("import_entries", {**sent, "dry_run": False, "token": keep("import_entries", sent)["token"]})
    bring({"rows": import_rows(today), **IMPORT_UNITS})
    again = import_rows(today)
    bring({"rows": [again[1], *again[3:8]], **IMPORT_UNITS})  # nothing new
    keep("import_entries", {"rows": [{"kind": "bodyweight", "date": "soon", "weight": 80},
                                     {"kind": "weight", "date": "later"}], "dry_run": True, "weight_unit": "kg"})
    # Food alone needs no unit, so its result's units name none (fix round on 7e95ee9).
    keep("import_entries", {"rows": [{"kind": "food_entry", "date": (today - timedelta(days=50)).isoformat(),
                                      "entries": [{"description": "Oats", "kcal": 350, "meal": "breakfast"}]}]})
    return seen


IMPORT_UNITS = {"weight_unit": "lb", "distance_unit": "mi", "length_unit": "in"}


def import_rows(today: date) -> list[dict]:
    """An export of every kind, in lb, mi and in. Row 1 falls on every_result's 82 kg weigh-in 30 days back (day
    taken by its id), row 3 on row 2's day (day taken by row 2), row 6 repeats row 5, and row 9 names a lift that
    is not on the list."""
    def ago(n: int) -> str:
        return (today - timedelta(days=n)).isoformat()
    deadlift = {"kind": "lift_session", "date": ago(43), "notes": "From the old app",
                "sets": [{"exercise": "Deadlift", "weight": 315, "reps": 5, "times": 3}]}
    return [{"kind": "bodyweight", "date": ago(30), "weight": 181},
            {"kind": "bodyweight", "date": ago(45), "weight": 180},
            {"kind": "bodyweight", "date": ago(45), "weight": 179},
            {"kind": "measurement", "date": ago(44), "measurement_kind": "waist", "value": 33.5},
            deadlift, dict(deadlift),
            {"kind": "food_entry", "date": ago(42), "entries": [{"description": "Oats", "kcal": 350, "meal": "breakfast"}]},
            {"kind": "cardio_entry", "date": ago(41), "exercise": "Outdoor Run", "minutes": 30, "distance": 3.1},
            {"kind": "lift_session", "date": ago(40), "sets": [{"exercise": "Squat (Barbell)", "weight": 225, "reps": 5}]}]


# The fields a result gained on the stores the site uses (docs/rebirth.md): the one answer shape (Stage 8: a write's id,
# revision and summary, a read's summary), the reads folded in (Stage 8), the bound import (Stage 9), notes, items, the
# standing and the link (Stage 10), and the questions setting and earlier targets (figures-phase-1.md, 1n and 1b).
BINDS_A_PLAN = {"limits", "notes", "going_on", "more_notes", "notes_off"}  # test_what_binds_a_plan.py
CONTEXT_FIELDS = {"context", "context_complete", "context_cursor", "context_filters"}
GAINED = {
    "whoami": {"notes_note", "suggest_questions", "summary", "wants"}, "list_exercises": {"summary"}, "guide": {"summary"},
    "set_goal": {"revision", "summary"}, "get_progress": {"review", "climbing", "next_step", "wishes", *CONTEXT_FIELDS},
    "get_log": {"before", "complete", "import_note", "standing", "next_step", "wishes", "tracked"},
    "edit_entry": {"revision", "day", "undo", "proposal", "expires_at", "results", "held"},
    "restore_entry": {"revision", "day", "undo", "proposal", "expires_at", "results"},
    "delete_entry": {"revision", "matches"}, "find_food": {"repeat"}, "save_food": {"revision"}, "save_routine": {"revision"},
    "get_routines": BINDS_A_PLAN,
    "save_program": {"revision"}, "get_trends": {"import_note", "not_known", "wishes", *CONTEXT_FIELDS},
    "get_goals": {"wishes", *CONTEXT_FIELDS}, "get_figures": CONTEXT_FIELDS,  # first-time-set-up.md: the notes with it
    "import_entries": {"token", "expires_at", "batch", "changed", "more_changed", "accepted", "weight_review"},
    "get_data": {"view", "markdown", "returned", "complete", "cursor", "exercises", "relevant", "unread_constraints",
                 "earlier_targets", "results"},
}


def test_the_function_list_is_exactly_the_twelve(http):
    given, tools = tool_list(http, sign()), registered_tools(http)
    assert [t["name"] for t in given] == LISTED and list(tools) == REGISTERED
    for tool in given:  # as it is registered, whose title and hints are held below
        whole = tools[NAMED_AGAIN.get(tool["name"], tool["name"])]
        assert tool["description"] and (tool["title"], tool["annotations"]) == (whole["title"], whole["annotations"])
    for tool in tools.values():
        assert tool["title"] and tool["description"], tool["name"]
        hints = (READ_HINTS if tool["name"] in READS else SETTING_HINTS if tool["name"] in SETTINGS
                 else DELETE_HINTS if tool["name"] in DELETES else WRITE_HINTS)
        assert tool["annotations"] == {**hints, "title": tool["title"]}, tool["name"]
        schema = tool["inputSchema"]
        for obj in [schema, *schema.get("$defs", {}).values()]:
            for prop, spec in obj.get("properties", {}).items():
                assert spec.get("description"), f"{tool['name']}.{prop} has no description"
        if tool["name"] == "log":  # log-and-guide.md N6: no output schema; each answer is held to its kind's model
            assert "outputSchema" not in tool and "log" not in RESULTS
            continue
        out = tool["outputSchema"]
        assert out["type"] == "object" and out["properties"] and out["additionalProperties"] is False, tool["name"]
        if tool["name"] == "get_figures":  # new with the switch, so in no RESULTS: its own fields
            assert set(out["properties"]) == wire_fields(mcp_schemas.Figures) | GAINED["get_figures"]
            continue
        assert set(out["properties"]) == wire_fields(RESULTS[tool["name"]]) | GAINED.get(tool["name"], set())


def test_every_result_field_is_described(http):
    for tool in registered_tools(http).values():
        if tool["name"] == "log":  # no output schema (log-and-guide.md N6)
            continue
        out = tool["outputSchema"]
        for obj in [out, *out.get("$defs", {}).values()]:
            for prop, spec in obj.get("properties", {}).items():
                assert spec.get("description"), f"{tool['name']} result field {prop} has no description"


def test_the_arguments_are_typed_parameters(http):
    schemas = {name: t["inputSchema"] for name, t in registered_tools(http).items()}
    # The five are no longer registered (L6): their argument models' schemas, which log's kinds and guide read.
    schemas.update({name: LOG_ARGUMENTS[name].model_json_schema() for name in LOG_FUNCTIONS})
    # docs/rebirth.md, Stage 10, fewer calls: items, so kind is asked for by the answer, not the schema.
    assert list(schemas["log"]["properties"]) == ["kind", "items", "parts", "details", "date", "notes", "allow_repeat",
                                                  "key"]
    assert not schemas["log"].get("required")
    assert set(schemas["log"]["$defs"]["SaidNumberedPartIn"]["properties"]) == {
        "movement", "weight_kg", "weight_lb", "reps", "time_s", "distance_m", "exact", "minutes", "distance_km",
        "distance_mi", "set_number", "weight", "distance",  # Stage 8's numbered set, Stage 10's said numbers
        "reps_left", "warm_up"}  # figures-phase-2.md, 2m: of what is said of a set, these two; guide has the rest
    assert schemas["log"]["$defs"]["SaidNumberedPartIn"]["additionalProperties"] is True
    details = schemas["log"]["properties"]["details"]["anyOf"][0]
    assert (details["additionalProperties"], details["type"]) == (True, "object")  # its fields are listed besides
    assert list(schemas["guide"]["properties"]) == ["topic", "kind"] and not schemas["guide"].get("required")
    assert list(schemas["log_lifts"]["properties"]) == ["sets", "date", "notes", "allow_repeat", "new_session", "key",
                                                        "session_id"]
    assert schemas["log_lifts"]["required"] == ["sets"]
    assert list(schemas["log_bodyweight"]["properties"]) == ["kg", "lb", "date", "allow_repeat", "key", "intent", "mode",
                                                             "action", "proposal", "occurred_at"]
    assert list(schemas["set_goal"]["properties"]) == ["kind", "amount_of", "exercise",  # one-way-in.md: a day's or week's amount
                                                       "measurement_kind", "distance_km", "distance_mi",
                                                       "target_value", "at_weight", "scale", "grade",
                                                       "aim", "low", "high",  # figures-phase-3.md, 3h
                                                       "target_date", "text", "start_value",
                                                       "direction",  # first-chat.md, the second note of 2026-12-28
                                                       "weight_unit", "goal_id",
                                                       "status", "revision", "key"]
    assert not schemas["set_goal"].get("required")
    assert list(schemas["get_trends"]["properties"]) == ["context"]  # docs/rebirth.md, Stage 8: context with a read
    assert list(schemas["get_goals"]["properties"]) == ["include_closed", "context"]
    assert schemas["get_goals"]["properties"]["include_closed"]["type"] == "boolean"
    assert list(schemas["get_progress"]["properties"]) == ["exercise", "plan", "recovery_gap", "from_date", "to_date",
                                                           "scale", "context"]  # Stage 8: the pilot's reads folded in
    assert list(schemas["update_settings"]["properties"]) == [
        "time_zone", "calorie_target_kcal", "protein_target_g", "carbs_target_g", "fat_target_g",
        "target_sessions_per_week", "target_cardio_minutes_per_week",
        "add_back_exercise_kcal", "weight_unit", "distance_unit",
        "suggest_questions", "towards", "next_step", "detail", "missed", "key"]  # first-chat.md A3 and first-time-set-up.md 2: the answers. macros-and-asking.md P3: the daily goals; figures-phase-1.md 1n: the questions
    assert list(schemas["find_food"]["properties"]) == ["query", "limit", "repeat", "food_id", "servings"]
    assert list(schemas["log_food"]["properties"]) == ["entries", "date", "allow_repeat", "key"]
    assert list(schemas["log_food"]["$defs"]["FoodEntryIn"]["properties"]) == [
        "description", "meal", "kcal", "estimated", "portion", "protein_g", "carbs_g", "fat_g", "macros_estimated",
        "saved_food_id", "servings", "usda_fdc_id", "grams", "holds", "per", "id", "like", "times"]  # macros-and-asking.md: the five after estimated
    assert list(schemas["save_food"]["properties"]) == ["name", "serving_label", "kcal_per_serving", "estimated", "grams_per_serving",
                                                        "protein_g_per_serving", "carbs_g_per_serving",
                                                        "fat_g_per_serving", "macros_estimated", "items", "holds", "key"]
    assert schemas["save_food"]["required"] == ["name"]  # serving_label and kcal_per_serving: a relaxation only
    assert list(schemas["log_cardio"]["properties"]) == [
        "exercise", "minutes", "date", "distance_km", "distance_mi", "incline_pct", "speed_kmh", "speed_mph", "avg_hr",
        "machine_kcal", "notes", "allow_repeat", "key", "occurred_at"]
    assert list(schemas["list_exercises"]["properties"]) == ["kind", "category", "search"]  # exercise-list.md R8
    assert schemas["whoami"]["properties"] == {}
    one_set = schemas["log_lifts"]["$defs"]["NumberedSetIn"]  # exercise-list.md R3: log_lifts' own set model
    assert one_set["properties"]["reps"]["anyOf"][0]["type"] == "integer"
    # units.md R9: weight_kg or weight_lb. exercise-list.md R6: reps, a time or a distance, by the lift.
    assert set(one_set["required"]) == {"exercise"}


# The fields that came with the stores the site uses and that no plain call of every_result meets, by what brings each:
# their own tests hold an answer with each of them to its published schema.
NOTES_ASKED = {"context", "context_complete", "context_cursor", "context_filters"}  # test_rebirth_context_on_request.py
BIG_CHANGE = {"proposal", "expires_at"}  # a weigh-in that waits for a yes: test_calls_items.py, test_calls_runner.py
SEVERAL = {"results", "undo"}  # items: test_calls_items.py
OFFERED_ONCE = {"ask", "worth_saying", "say_it"}  # test_asks.py, test_replies.py
MET_ELSEWHERE = {
    "get_progress": {"climbing", "review", "next_step", *NOTES_ASKED},  # test_rebirth_folded.py, test_setup_next_step.py
    # an import still being written: test_import_parts_readers.py; test_setup_next_step.py; test_a_day_of_what_was_taken.py
    "get_log": {"import_note", "next_step", "tracked"},
    "get_trends": {"import_note", *NOTES_ASKED}, "get_goals": {"limits", *NOTES_ASKED},
    "set_goal": {"limit", "offer"},  # with limits, and a goal that is reached: test_goal_aims.py
    "edit_entry": {*BIG_CHANGE, *SEVERAL, "held"}, "restore_entry": {*BIG_CHANGE, *SEVERAL},  # held: test_asks.py
    "find_food": {"repeat"},  # test_rebirth_folded.py
    "get_routines": BINDS_A_PLAN,
    "import_entries": {"accepted", "weight_review"},  # test_import_parts.py, test_rebirth_import_batch.py
    # queries: test_rebirth_folded.py; area context: test_rebirth_memory.py; earlier_targets: test_targets_held.py
    "get_data": {"results", "view", "markdown", "returned", "complete", "cursor", "exercises", "relevant",
                 "unread_constraints", "earlier_targets"},
    # first_log comes with an account's first entry alone: test_calls_first_log.py
    "log_lifts": {"held", "next_step", "note", *OFFERED_ONCE}, "log_bodyweight": OFFERED_ONCE, "log_cardio": OFFERED_ONCE,
    "log_measurement": {"first_log", *OFFERED_ONCE}, "log_food": {"first_log", "changed", "new", *OFFERED_ONCE},  # test_food_holds.py
    "save_food": {"note", "new"},  # test_saved_food_holds.py
}


def test_every_real_result_validates_and_its_keys_are_the_models(http, zoneless):
    seen = every_result(http, sign())
    for name, results in seen.items():
        keys: set[str] = set()
        fields: set[str] = set()
        for result, model in results:
            model.model_validate(result)
            keys |= set(result)
            fields |= wire_fields(model)
        elsewhere = MET_ELSEWHERE.get(name, set())  # one of them may be met here too: ask, by the hour the test runs
        assert elsewhere <= fields and keys - elsewhere == fields - elsewhere, (name, keys ^ fields)  # every field used, no key unmodelled


def unmodelled(value: Any, model, path: str) -> set[str]:
    """Every key in a result, at any depth, that its model has no field for. Nested models ignore extras when they
    validate, so a key they lack would pass silently and go unpublished; this finds it. Fields typed as a plain dict
    (an entry with every stored column) are not walked, nor the other keys of a model that says it is open. Of a field that holds one of several models (a day of weight or of
    a measurement), the one that fits best is the one it is."""
    import typing

    from pydantic import BaseModel

    def models(annotation) -> list:
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            return [annotation]
        return [m for arg in typing.get_args(annotation) for m in models(arg)]

    def open_dict(annotation) -> bool:
        return dict in (annotation, typing.get_origin(annotation)) or any(
            open_dict(arg) for arg in typing.get_args(annotation) if not isinstance(arg, (str, int)))

    if isinstance(value, list):
        return set().union(set(), *(unmodelled(v, model, path) for v in value))
    if not isinstance(value, dict):
        return set()
    fields = {field.alias or name: field for name, field in model.model_fields.items()}
    found = set()
    for key, inner in value.items():
        if key not in fields:
            found |= set() if model.model_config.get("extra") == "allow" else {f"{path}.{key}"}
        elif (nested := models(fields[key].annotation)) and not open_dict(fields[key].annotation):
            found |= min((unmodelled(inner, one, f"{path}.{key}") for one in nested), key=len)
    return found


# What a weigh-in and a measurement gained in their stores (docs/rebirth.md, What a switched entry has), in log's answers
# only: log publishes no output schema (log-and-guide.md N6), so nothing here goes unpublished that a reader could look up.
LOG_GAINS = {f"log_bodyweight.weigh_in.{f}" for f in ("revision", "zone", "occurred_at", "original_time",
                                                      "original_value", "original_unit")} | {
    f"log_measurement.measurement.{f}" for f in ("zone", "original_time")}


def test_every_key_of_every_real_result_is_modelled_at_every_depth(http, zoneless):
    seen = every_result(http, sign())
    missing = set().union(*(unmodelled(r, model, name) for name, results in seen.items() for r, model in results))
    assert missing == LOG_GAINS
    assert any(e.get("saved_food_name") for r, _ in seen["get_log"] for d in r["days"]
               for meal in d["food"]["meals"].values() for e in meal)  # the saved roti is in there to be walked


def test_a_service_field_with_no_schema_entry_fails_the_check():
    with pytest.raises(ValueError):
        RESULTS["list_exercises"].model_validate({"exercises": [], "surprise": 1})


def test_results_are_the_services_own_dicts(http):
    token = sign()
    ok(http, token, "log", {"kind": "lifts", "parts": squat_parts(100)})
    account = one_user().id
    listed = services.list_exercises(account)
    # The one answer shape (docs/rebirth.md, Stage 8): a read says itself in one line, summary.
    assert ok(http, token, "list_exercises") == {**listed, "summary": f"{len(listed['exercises'])} exercises listed."}
    # Stage 10, the page a link opens: the read's own links give way to the one link that draws it.
    assert ok(http, token, "get_progress") == {**services.get_progress(account), "links": drawn("progress")}
    assert ok(http, token, "get_progress", {"exercise": "back squat"}) == {
        **services.get_progress(account, "back squat"), "links": drawn("lift:back-squat")}
    who, own = ok(http, token, "whoami"), services.whoami(account)
    assert who == {
        **told(own), "summary": f"Today for the person is {own['today']}."}


def drawn(show: str) -> dict:
    """The links of one of the four reads: the page that draws it (docs/rebirth.md, Stage 10, the page a link opens)."""
    return {"view": f"https://spotter.example.app/view?show={show}"}


def test_an_error_is_flagged_and_carries_the_fix_as_structure_and_text(http):
    result = call(http, sign(), "log", {"kind": "lifts", "parts": [{"movement": "Back Squatt", "weight_kg": 100,
                                                                      "reps": 5}]})
    assert result["isError"] is True
    error = result["structuredContent"]
    assert error["error"] == "unknown_exercise" and error["message"] and error["fix"]
    assert error["closest"][0] == "Back Squat" and error["errors"]  # extra keys pass through
    assert result["content"][0]["text"] == compact(error)
    assert sessions_logged() == 0


def test_a_list_exercises_error_is_flagged(http):
    error = failed(http, sign(), "list_exercises", {"kind": "swimming"})
    assert error["error"] == "invalid_field" and "lift" in error["fix"]


def test_log_lifts_twice_adds_to_the_session_and_new_session_logs_another(http):
    token = sign()
    sent = {"kind": "lifts", "parts": squat_parts(100), "notes": "Easy"}
    first = ok(http, token, "log", sent)
    again = ok(http, token, "log", sent)
    assert first["duplicate"] is False and again["duplicate"] is False
    assert again["id"] == first["id"] and "note" not in again and len(again["session"]["sets"]) == 6
    assert sessions_logged() == 1
    repeat = ok(http, token, "log", {**sent, "details": {"new_session": True}})
    assert repeat["duplicate"] is False and repeat["id"] != first["id"]
    assert sessions_logged() == 2


@pytest.mark.parametrize("name, arguments, field", [
    ("log", {"kind": "bodyweight", "details": {"kg": "heavy"}}, "details.kg must be a number, not 'heavy'."),
    ("log", {"kind": "lifts", "parts": [{"movement": "Back Squat", "weight_kg": 100, "reps": "five"}]},
     "Part 1: reps must be a whole number, not 'five'."),
    ("log", {"kind": "lifts", "parts": "not a list"}, "parts must be a list, not 'not a list'."),
    ("set_goal", {"goal_id": "twelve", "status": "dropped"}, "goal_id must be a whole number, not 'twelve'."),
    ("log", {"kind": "lifts", "parts": squat_parts(100), "allow_repeat": "perhaps"},
     "allow_repeat must be true or false, not 'perhaps'."),
], ids=["kg as text", "reps as text", "parts not a list", "goal_id as text", "allow_repeat not a bool"])
def test_a_wrong_typed_argument_is_a_tool_error_naming_the_field(http, name, arguments, field):
    """inputs.md D11: was the library's text, the field's path on a line of its own. Now Spotter's own refusal. The
    four that went through the five go through log (L6): its refusal names each field as log was sent it."""
    result = call(http, sign(), name, arguments)
    assert result["isError"] is True
    assert (result["structuredContent"]["error"], result["structuredContent"]["message"]) == ("invalid_field", field)
    assert sessions_logged() == 0


def test_whoami_gives_no_id_of_the_account_or_of_the_sign_in(http):
    who = whoami(http, sign(claims(sub="user_01OTHER")))
    row = one_user()
    assert row.subject == "user_01OTHER" and not {"user_id", "account_id", "sign_in"} & set(who)
    assert who["claude_can"] == "log_delete"  # switch decision 2: was log


def test_whoami_notes_the_time_zone_until_one_is_set(http, zoneless):
    token = sign()
    first = whoami(http, token)
    assert first["time_zone"] is None and "time zone" in first["time_zone_note"]
    services.update_settings(account_id_of(token), {"time_zone": "Europe/London"}, "web")
    after = whoami(http, token)
    assert after["time_zone"] == "Europe/London" and "time_zone_note" not in after


# ---------------------------------------------------------------- userinfo

def test_userinfo_is_asked_when_the_row_lacks_email_or_name_and_stored(http, provider):
    whoami(http, sign())
    assert provider.count("/oauth2/userinfo") == 1
    row = one_user()
    assert (row.email, row.name) == ("asha@example.com", "Asha Test")


def test_a_complete_row_is_never_looked_up(http, provider, make_user):
    make_user(subject="user_01TEST", email="kept@example.com", name="Kept Name")
    for _ in range(3):
        who = whoami(http, sign())
    assert provider.count("/oauth2/userinfo") == 0
    assert (who["email"], who["name"]) == ("kept@example.com", "Kept Name")


def test_once_stored_userinfo_is_not_asked_again(http, provider, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(mcp_server, "clock", lambda: now[0])
    token = sign()
    ok(http, token, "whoami")
    now[0] += mcp_server.LOOKUP_EVERY * 10  # long after the window: the row is complete, so still no lookup
    for name in ("whoami", "list_exercises", "get_progress"):
        ok(http, token, name)
    assert provider.count("/oauth2/userinfo") == 1


def test_a_failing_userinfo_is_asked_once_within_the_window(http, provider, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(mcp_server, "clock", lambda: now[0])
    provider.userinfo = OSError("down")
    token = sign()
    for _ in range(3):
        whoami(http, token)
    assert provider.count("/oauth2/userinfo") == 1
    now[0] += mcp_server.LOOKUP_EVERY - 1
    whoami(http, token)
    assert provider.count("/oauth2/userinfo") == 1
    now[0] += 2  # the window has passed
    whoami(http, token)
    assert provider.count("/oauth2/userinfo") == 2


def test_a_partial_answer_is_stored_and_the_rest_waits_for_the_window(http, provider):
    provider.userinfo = {"sub": "user_01TEST", "email": "only@example.com"}
    whoami(http, sign())
    whoami(http, sign())
    assert provider.count("/oauth2/userinfo") == 1
    row = one_user()
    assert (row.email, row.name) == ("only@example.com", None)


def test_the_lookup_memo_is_bounded():
    memo = mcp_server.LookupMemo(every=600, size=3)
    assert all(memo.should_ask(f"user_{i}") for i in range(5))
    assert len(memo._asked) == 3 and "user_0" not in memo._asked
    assert memo.should_ask("user_0") is True and memo.should_ask("user_4") is False


# ---------------------------------------------------------------- identity and database errors

def test_a_new_subject_is_refused_whatever_the_cap(make_client):
    with db.session_scope() as s:
        assert s.scalar(select(func.count()).select_from(User)) == 0  # it starts with no user row
    for cap in (0, None):  # the cap at 0, and unset
        client = make_client(signups_per_day=cap)
        error = failed(client, sign(seed=False), "whoami")
        assert error["error"] == "consent_required" and error["fix"]
        assert failed(client, sign(seed=False), "log",
                      {"kind": "lifts", "parts": squat_parts(100)})["error"] == "consent_required"
        with db.session_scope() as s:
            assert s.scalar(select(func.count()).select_from(User)) == 0  # no row made


def test_a_database_that_cannot_be_reached_is_database_unavailable(make_client, logs):
    missing = TEST_DIR / "absent-mcp" / "none.db"
    client = make_client()  # a process starts only on a database it can check (docs/rebirth.md): this one is lost after
    config.use_settings(settings(database_url=f"sqlite:///{missing.as_posix()}"))
    try:
        result = call(client, sign(), "whoami")
    finally:
        db.dispose()
    assert result["isError"] is True
    assert result["structuredContent"]["error"] == "database_unavailable" and result["structuredContent"]["fix"]
    assert "OperationalError" in logs.text and "call log could not be written" in logs.text
    assert not missing.parent.exists()


# ---------------------------------------------------------------- nothing blocks the event loop

def test_no_database_session_is_opened_on_the_event_loop(http, monkeypatch):
    opened: list[tuple[int, bool]] = []
    loop_threads: set[int] = set()
    real_new_session, real_token = db.new_session, mcp_server.get_access_token

    def recording_session():
        try:
            asyncio.get_running_loop()
            on_loop = True
        except RuntimeError:
            on_loop = False
        opened.append((threading.get_ident(), on_loop))
        return real_new_session()

    def recording_token():
        loop_threads.add(threading.get_ident())  # the wrapper reads the token on the loop
        return real_token()

    monkeypatch.setattr(db, "new_session", recording_session)
    monkeypatch.setattr(mcp_server, "get_access_token", recording_token)
    token = sign()
    calls = [("whoami", {}), ("list_exercises", {}), ("log", {"kind": "lifts", "parts": squat_parts(100)}),
             ("log", {"kind": "bodyweight", "details": {"kg": 80}}), ("get_progress", {}),
             ("set_goal", {"kind": "lift", "exercise": "Back Squat", "target_value": 150,
                           "target_date": (date.today() + timedelta(days=90)).isoformat()}),
             ("update_settings", {"time_zone": "Europe/London"}),
             ("get_log", {"days": 3}), ("log", {"kind": "measurement", "details": {"kind": "waist", "value": 84}}),
             ("find_food", {"query": "dal"}),
             ("log", {"kind": "food", "details": {"entries": [{"description": "Dal", "kcal": 180}]}}),
             ("save_food", {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}),
             ("log", {"kind": "cardio", "parts": [{"movement": "Treadmill Walk", "minutes": 30}]})]
    calls += [("get_trends", {}), ("get_goals", {"include_closed": True})]
    for name, arguments in calls:
        ok(http, token, name, arguments)
    assert len(loop_threads) >= 1
    assert len(opened) >= 3 * len(calls)  # the person, the service and the call log, each call
    assert not any(on_loop for _, on_loop in opened)
    assert not {thread for thread, _ in opened} & loop_threads


# ---------------------------------------------------------------- resources and the instructions

def read_resource(client: TestClient, token: str, uri: str) -> dict:
    r = rpc(client, "resources/read", {"uri": uri}, token=token)
    assert r.status_code == 200, r.text
    contents = r.json()["result"]["contents"]
    assert len(contents) == 1
    return contents[0]


def test_the_two_resources_are_listed_and_read_back(http):
    token = sign()
    listed = rpc(http, "resources/list", token=token).json()["result"]["resources"]
    assert {r["uri"]: r["mimeType"] for r in listed} == {"spotter://can-and-cant": "text/markdown",
                                                          "spotter://exercises": "application/json"}
    doc = read_resource(http, token, "spotter://can-and-cant")
    assert doc["mimeType"] == "text/markdown" and doc["text"] == agent_text.CAN_AND_CANT.read_text(encoding="utf-8")
    exercises = read_resource(http, token, "spotter://exercises")
    assert exercises["mimeType"] == "application/json"
    # exercise-list.md R8: the resource is every row; the bare call is the person's own, the usual lifts and cardio.
    assert json.loads(exercises["text"]) == services.all_exercises()
    assert ok(http, token, "list_exercises")["count"] == len(services.all_exercises()["exercises"])


def test_resource_reads_are_not_in_the_call_log(http):
    token = sign()
    read_resource(http, token, "spotter://exercises")
    read_resource(http, token, "spotter://can-and-cant")
    with db.session_scope() as session:
        assert session.scalar(select(func.count()).select_from(CallLog)) == 0


def test_can_and_cant_names_exactly_the_twelve_functions():
    text = CAN_AND_CANT.read_text(encoding="utf-8")
    named = set(re.findall(r"`([a-z_]+)`", text))
    service_functions = {name for name in services.__all__ if callable(getattr(services, name))}
    # It names no function a new chat cannot call (restore_entry, say): the five are not in a new chat's list.
    assert named & service_functions <= set(FUNCTIONS)
    assert set(FUNCTIONS) <= named  # and it names every function a new chat lists
    # The line under the table that named the five for a chat opened before log and guide went at deploy 2 (L6,
    # log-and-guide.md rows 22 to 25): no line names any of them.
    naming = [line for line in text.splitlines() if any(re.search(rf"\b{name}\b", line) for name in LOG_FUNCTIONS)]
    assert naming == []


def test_can_and_cant_states_the_limit_the_delete_consent_and_that_an_edit_keeps_what_it_replaces():
    text = " ".join(CAN_AND_CANT.read_text(encoding="utf-8").split())
    assert f"at most {services.WRITE_LIMIT} writes in any {services.WRITE_WINDOW_MINUTES} minutes" in text
    assert "a refused one too" in text  # refused writes count against the limit
    assert "The assistant can delete unless the person has turned deleting off in Settings" in text  # switch: was "only when"
    assert "An edit keeps the values from before it: `restore_entry` with `undo_edit` brings them back." in text


# ---------------------------------------------------------------- tools/mcp_call.py

def _mcp_call_module():
    import importlib.util

    from app.config import ROOT

    spec = importlib.util.spec_from_file_location("mcp_call", ROOT / "tools" / "mcp_call.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_mcp_call_takes_https_or_localhost_only():
    tool = _mcp_call_module()
    assert tool.endpoint("https://spotter.example.app") == "https://spotter.example.app/mcp"
    assert tool.endpoint("https://spotter.example.app/mcp/") == "https://spotter.example.app/mcp"
    assert tool.endpoint("http://localhost:8000") == "http://localhost:8000/mcp"
    assert tool.endpoint("http://127.0.0.1:8000/mcp") == "http://127.0.0.1:8000/mcp"
    assert tool.endpoint("http://spotter.example.app/mcp") is None
    assert tool.endpoint("ftp://localhost/mcp") is None


def test_mcp_call_refuses_redirects():
    import urllib.error
    import urllib.request

    tool = _mcp_call_module()
    request = urllib.request.Request("https://spotter.example.app/mcp", headers={"Authorization": "Bearer x"})
    with pytest.raises(urllib.error.HTTPError):
        tool._RefuseRedirects().redirect_request(request, None, 302, "Found", {}, "https://elsewhere.example/")


def test_mcp_call_needs_the_token_in_the_environment(monkeypatch, capsys):
    tool = _mcp_call_module()
    monkeypatch.delenv("SPOTTER_TOKEN", raising=False)
    assert tool.main(["mcp_call.py", "https://spotter.example.app", "whoami", "{}"]) == 2
    assert "SPOTTER_TOKEN" in capsys.readouterr().out
    assert tool.main(["mcp_call.py", "http://spotter.example.app", "whoami", "{}"]) == 2


# ---------------------------------------------------------------- every argument reaches the service

# Every optional argument of every function, with a value to send. The required ones go in REQUIRED.
OPTIONAL_ARGUMENTS = {
    "whoami": {},
    "list_exercises": {"kind": "lift", "category": "push", "search": "press"},
    "log": {"parts": [{"movement": "squat", "weight_kg": 100, "reps": 5}], "details": {"new_session": True},
            "date": "2026-01-02", "notes": "Notes", "allow_repeat": True},  # log-and-guide.md
    "guide": {"topic": "food", "kind": "food"},
    "set_goal": {"kind": "lift", "exercise": "Back Squat", "measurement_kind": "waist", "distance_km": 5.5,
                 "distance_mi": 3.4, "target_value": 150.5, "target_date": "2099-01-01", "text": "Text",
                 "start_value": 100.5, "weight_unit": "lb", "goal_id": 7, "status": "open", "revision": 3,
                 "at_weight": 80.5, "scale": "V", "grade": "V6", "aim": "hold", "low": 95, "high": "V6",
                 "direction": "up",  # first-chat.md, the second note of 2026-12-28
                 "amount_of": "steps"},  # one-way-in.md
    "get_progress": {"exercise": "Back Squat", "plan": True, "recovery_gap": "sleep", "from_date": "2026-01-02",
                     "to_date": "2026-01-03", "scale": "V", "context": True},
    "update_settings": {"time_zone": "Asia/Kolkata", "calorie_target_kcal": 2200, "target_sessions_per_week": 4,
                        "protein_target_g": 150, "carbs_target_g": 250, "fat_target_g": 70,  # macros-and-asking.md
                        "target_cardio_minutes_per_week": 150, "add_back_exercise_kcal": True, "weight_unit": "lb",
                        "distance_unit": "mi", "suggest_questions": False,
                        "towards": ["goal:3", "note:12"], "next_step": "no", "detail": "full", "missed": "briefly"},
    "get_log": {"date": "2026-01-02", "days": 7},
    "edit_entry": {"revision": 3, "date": "2026-01-02", "notes": "Notes", "sets": squat(105), "kg": 80.5, "lb": 177.5, "value": 84.5, "unit": "in",
                   "estimated": True,
                   "word": "flu", "moment": "after", "method": "seated",
                   "meal": "lunch", "description": "Dal", "kcal": 150.0, "exercise": "Treadmill Walk", "minutes": 30.0,
                   "distance_km": 3.5, "distance_mi": 2.2, "incline_pct": 2.0, "speed_kmh": 7.0, "speed_mph": 4.3,
                   "avg_hr": 130, "machine_kcal": 210, "protein_g": 30.5, "carbs_g": 40.5, "fat_g": 10.5,
                   "portion": "a bowl",  # macros-and-asking.md
                   "grams": 150.5, "servings": 1.5,  # the note of 2026-12-28: an amount corrected takes its numbers with it
                   "scale": "V", "grade": "V5", "attempts": 3, "completed": True},  # Stage 8: a climb's
    "restore_entry": {"undo_edit": True, "revision": 3},
    "delete_entry": {"confirm": "0123456789ab", "revision": 3},  # switch decision 7: the second call's code
    "find_food": {"limit": 5},
    "save_food": {"serving_label": "1 roti", "kcal_per_serving": 120.0, "grams_per_serving": 40.0,
                  "protein_g_per_serving": 3.5, "carbs_g_per_serving": 18.5, "fat_g_per_serving": 0.5,
                  "estimated": True, "macros_estimated": True, "items": [{"description": "Dal", "kcal": 180.0}, {"saved_food_id": 7, "servings": 2.0}],
                  "holds": [{"name": "Iron", "amount": 2.5, "unit": "mg", "from": "label"}]},
    "get_trends": {"context": True},
    "get_goals": {"include_closed": True, "context": True},
    "import_entries": {"dry_run": False, "weight_unit": "lb", "distance_unit": "mi", "length_unit": "in",
                       "token": "0123456789ab", "source": "Old app", "own": ["Zercher Squat"]},
    "send_feedback": {"doing": "Doing", "expected": "Expected", "happened": "Happened", "topic": "pages"},
    "set_look": {"colour": "#2ec27e", "hide": ["water"], "show": ["fat"], "lead": "protein", "chart": "dial", "size": "short",
                 "cards": "questions", "standard": True, "own": {"letters": "serif"}, "new": True, "back": True, "keep": True},
    "save_routine": {"revision": 3},  # routines.md: name and lifts are required, a lift's weight_kg sits inside lifts
    "save_program": {"start_on": "2026-01-05", "revision": 3},  # routines-and-programs.md: name and blocks are required
    "get_routines": {},
    "what_is_logged": {},  # data-on-request.md: no arguments
    "get_data": {"fields": ["kcal"], "filters": {"meal": "lunch"}, "from_date": "2026-01-02", "to_date": "2026-01-03",
                 "group_by": ["week"], "totals": {"kcal": ["sum"]}, "order": "-kcal_sum", "limit": 5,
                 "cursor": "c1.x"},
}
# Published too, but for a call of another shape, which the table's one call cannot also be: what each does is held in
# the file named.
OF_ANOTHER_CALL = {
    "log": {"items"},  # tests/test_calls_items.py
    "edit_entry": {"items",  # tests/test_calls_items.py
                   "weight", "distance",  # in place of kg, lb, distance_km and distance_mi: tests/test_calls_reading.py
                   "details", "set_details",  # what was said beside the numbers: tests/test_details_said.py
                   "text", "state", "until", "note_kind", "subject", "body_region",
                   "about", "lasts", "unsaid", "for_date"},  # a note's alone, taken only with notes on: tests/test_notes_surface.py
    "restore_entry": {"items"},  # tests/test_calls_items.py
    "delete_entry": {"about"},  # in place of kind and entry_id: tests/test_notebook.py
    "get_log": {"before", "card"},  # in place of date: tests/test_rebirth_folded.py
    "find_food": {"repeat", "food_id", "servings"},  # another service's: tests/test_rebirth_folded.py
    "get_data": {"queries", "view"},  # in place of area, and of area context alone: tests/test_rebirth_folded.py
}
REQUIRED = {"log": {"kind": "lifts"},
            "edit_entry": {"kind": "lift_session", "entry_id": 7},
            "restore_entry": {"kind": "measurement", "entry_id": 7},
            "delete_entry": {"kind": "bodyweight", "entry_id": 7},
            "find_food": {"query": "banana"},
            "save_food": {"name": "Roti"},  # macros-and-asking.md: serving_label and kcal_per_serving optional
            "import_entries": {"rows": [{"kind": "bodyweight", "date": "2026-01-02", "weight": 180.5},
                                        {"kind": "lift_session", "date": "2026-01-03", "notes": "Old app",
                                         "sets": [{"exercise": "Deadlift", "weight": 315.0, "reps": 5, "times": 3}]},
                                        {"kind": "food_entry", "date": "2026-01-03",
                                         "entries": [{"description": "Oats", "kcal": 350.0, "meal": "breakfast"}]},
                                        {"kind": "cardio_entry", "date": "2026-01-04", "exercise": "Outdoor Run",
                                         "minutes": 30.0, "distance": 3.1, "speed": 6.2}]},
            "send_feedback": {"text": "Text"},
            "save_routine": {"name": "Push day", "lifts": [{"exercise": "Bench Press", "sets": 3, "reps": 8}]},
            "save_program": {"name": "PPL", "blocks": [{"weeks": 8, "days": [{"weekday": "monday",
                                                                              "routine": "Push day"}]}]},
            "get_data": {"area": "food"}}
DATA_WRITES = {"log_lifts", "log_bodyweight", "set_goal", "update_settings", "log_measurement", "log_food",
               "save_food", "log_cardio", "import_entries", "save_routine", "save_program", "set_look"}


# What the site's read runs, for a read that is not the service of its name (get_trends: first-time-set-up.md, piece 3).
READ_BY = {"get_progress": (mcp_server.progress, "review"), "get_log": (mcp_server.log_service, "get_log_page"),
           "get_trends": (mcp_server.review, "get_trends")}


def spy_on_services(monkeypatch) -> dict[str, tuple]:
    """Replace each service with one that records what it was given and answers with an error."""
    received: dict[str, tuple] = {}
    for name in SERVED:
        def spy(*args, _name=name, **kwargs):
            received[_name] = (args, kwargs)
            return {"error": "spy", "message": "Recorded.", "fix": "None."}

        monkeypatch.setattr(services, name, spy, raising=False)
        if name in READ_BY:
            monkeypatch.setattr(*READ_BY[name], spy)
    return received


# What log's step tells its kind's service besides: a set with no load is a refusal there to answer (Stage 9, fix job F),
# a plain walk or run is said as one, and the USDA foods were looked up before the lock (Stage 10, fewer calls).
STEP_TELLS = {"log_lifts": {"no_load": True}, "log_cardio": {"plain": True}, "log_food": {"foods": {}},
              "log_measurement": {"take_place": False}}


def service_input(name: str, account: int, arguments: dict) -> tuple:
    """What the service should receive for these arguments: (positional, keyword)."""
    if name == "log_lifts":  # allow_repeat is taken and read by nothing, so it is not passed on (gym-logging.md 3)
        return (account, {k: v for k, v in arguments.items() if k != "allow_repeat"}, "claude"), STEP_TELLS[name]
    if name == "log_bodyweight":  # each weigh-in is a reading of its own (docs/rebirth.md, Stage 10, fewer calls)
        return (account, {"mode": "reading", **arguments}, "claude"), {}
    if name in DATA_WRITES:
        return (account, arguments, "claude"), STEP_TELLS.get(name, {})
    if name == "list_exercises":
        return (account, arguments.get("kind"), arguments.get("category"), arguments.get("search")), {}
    if name == "get_progress":
        return (account, arguments.get("exercise")), {
            "plan": arguments.get("plan", False),
            **{k: arguments.get(k) for k in ("recovery_gap", "scale", "from_date", "to_date")}}
    if name == "find_food":
        return (account, arguments["query"]), {k: v for k, v in arguments.items() if k == "limit"}
    if name == "get_log":
        return (account,), {"climbs": True, "date": None, "before": None, **arguments}
    if name == "get_goals":
        return (account,), {k: v for k, v in arguments.items() if k == "include_closed"}
    if name == "edit_entry":
        changes = {k: v for k, v in arguments.items() if k not in ("kind", "entry_id")}
        return (account, arguments["kind"], arguments["entry_id"], changes, "claude"), {}
    if name == "restore_entry":  # who calls, for the version an undo keeps, and undo_edit only when sent
        flags = {k: v for k, v in arguments.items() if k in ("undo_edit", "revision")}
        return (account, arguments["kind"], arguments["entry_id"], "claude"), flags
    if name == "delete_entry":  # who calls, so a delete takes two calls (switch decision 7), and confirm when sent
        flags = {k: v for k, v in arguments.items() if k in ("confirm", "revision")}
        # and the wrapper's check of the switch, for the service to run again under the lock (hardening D1)
        return (account, arguments["kind"], arguments["entry_id"], "claude"), {**flags,
                                                                             "may_delete": mcp_server.DELETE_CHECK}
    if name in ("send_feedback", "get_data"):  # no by: a note comes only through MCP (feedback.md R3); a read
        return (account, arguments), {}
    return (account,), {}


def test_the_argument_table_lists_every_optional_argument(http):
    for tool in registered_tools(http).values():
        schema = tool["inputSchema"]
        optional = set(schema["properties"]) - set(schema.get("required", []))
        # Every write function also takes key (idempotency.md decision 10). It is no service's argument, so it is
        # not in the table: tests/test_idempotency.py sends it to every write function and holds that it stops here.
        keyed = {"key"} if tool["name"] in services.WRITE_FUNCTIONS else set()
        name = tool["name"]
        if name == "get_figures":  # its one service takes them as they are named: tests/test_calls_surface.py
            assert (optional, schema.get("required", [])) == (  # one-read.md B: show may be left out beside a question
                {"show", "question", "about", "then", "over", "from_date", "to_date", "context", "card"}, [])
            continue
        assert not set(OPTIONAL_ARGUMENTS[name]) & OF_ANOTHER_CALL.get(name, set()), name
        # With items, queries or a delete's about in their place, a kind, an entry_id or an area is asked for by the answer, not the
        # schema (docs/rebirth.md, Stage 10, fewer calls).
        asked = set(REQUIRED.get(name, {})) if {"items", "queries", "about"} & OF_ANOTHER_CALL.get(name, set()) else set()
        assert optional == set(OPTIONAL_ARGUMENTS[name]) | OF_ANOTHER_CALL.get(name, set()) | asked | keyed, name
        assert set(schema.get("required", [])) == set(REQUIRED.get(name, {})) - asked, name


# The five's services, which log reaches (L6: the five are no longer registered): for each, (log's call, the same
# arguments in the kind's own shape), every field first and the fewest second, as REQUIRED and OPTIONAL_ARGUMENTS held
# them for the five before.
DAY_SENT = "2026-01-02"
AT_SENT = "2026-01-02T07:30:00+00:00"
WEIGH_IN_SAID = {"intent": "unclear", "mode": "reading", "action": "confirm", "proposal": "p", "occurred_at": AT_SENT}
MEASURE_SAID = {"mode": "total", "unit": "in", "occurred_at": AT_SENT}
THROUGH_LOG = {
    "log_lifts": [
        ({"kind": "lifts", "parts": squat_parts(100), "date": DAY_SENT, "notes": "Notes", "allow_repeat": True,
          "details": {"new_session": True, "session_id": 7}},
         {"sets": squat(100), "date": DAY_SENT, "notes": "Notes", "allow_repeat": True, "new_session": True,
          "session_id": 7}),
        ({"kind": "lifts", "parts": squat_parts(100)}, {"sets": squat(100)})],
    "log_bodyweight": [  # units.md: kg or lb. An answer to a weigh-in that waits needs a key, which stops at the wrapper
        ({"kind": "bodyweight", "details": {"kg": 80.5, "lb": 177.5, **WEIGH_IN_SAID}, "date": DAY_SENT,
          "allow_repeat": True, "key": "weigh-in-1"},
         {"kg": 80.5, "lb": 177.5, **WEIGH_IN_SAID, "date": DAY_SENT, "allow_repeat": True}),
        ({"kind": "bodyweight"}, {})],
    "log_measurement": [
        ({"kind": "measurement", "details": {"kind": "waist", "value": 84.5, **MEASURE_SAID}, "date": DAY_SENT,
          "allow_repeat": True},
         {"kind": "waist", "value": 84.5, **MEASURE_SAID, "date": DAY_SENT, "allow_repeat": True}),
        ({"kind": "measurement", "details": {"kind": "waist", "value": 84.5}}, {"kind": "waist", "value": 84.5})],
    "log_food": [
        ({"kind": "food", "details": {"entries": [{"description": "Dal", "kcal": 180.0}]}, "date": DAY_SENT,
          "allow_repeat": True},
         {"entries": [{"description": "Dal", "kcal": 180.0}], "date": DAY_SENT, "allow_repeat": True}),
        ({"kind": "food", "details": {"entries": [{"description": "Dal", "kcal": 180.0}]}},
         {"entries": [{"description": "Dal", "kcal": 180.0}]})],
    "log_cardio": [
        ({"kind": "cardio", "parts": [{"movement": "Treadmill Walk", "minutes": 30.0, "distance_km": 3.5,
                                       "distance_mi": 2.2}],
          "details": {"incline_pct": 2.0, "speed_kmh": 7.0, "speed_mph": 4.3, "avg_hr": 130, "machine_kcal": 210,
                      "occurred_at": AT_SENT},
          "date": DAY_SENT, "notes": "Easy", "allow_repeat": True},
         {"exercise": "Treadmill Walk", "minutes": 30.0, "date": DAY_SENT, "distance_km": 3.5, "distance_mi": 2.2,
          "incline_pct": 2.0, "speed_kmh": 7.0, "speed_mph": 4.3, "avg_hr": 130, "machine_kcal": 210, "notes": "Easy",
          "allow_repeat": True, "occurred_at": AT_SENT}),
        ({"kind": "cardio", "parts": [{"movement": "Treadmill Walk", "minutes": 30.0}]},
         {"exercise": "Treadmill Walk", "minutes": 30.0})],
}


@pytest.mark.parametrize("name", LOG_FUNCTIONS)
def test_every_argument_sent_through_log_reaches_the_kind_s_service_and_no_other(http, monkeypatch, name):
    """The five's rows of the test below, moved to log (L6): what was not sent is left out here too. The every-field
    call names every field of the kind's argument model but key, and the fewest its required ones, as the argument
    table held them for the five (key: tests/test_idempotency.py)."""
    schema = LOG_ARGUMENTS[name].model_json_schema()
    (_, every), (_, fewest) = THROUGH_LOG[name]
    assert set(every) == set(schema["properties"]) - {"key"}, name
    assert set(fewest) == set(schema.get("required", [])), name
    token = sign()
    whoami(http, token)
    account = one_user().id
    received = spy_on_services(monkeypatch)
    set_switch(account, "log_delete")
    for logged, own in THROUGH_LOG[name]:
        failed(http, token, "log", logged)
        assert received.pop(name) == service_input(name, account, own), logged


# The fields an edit of each kind takes.
EDITED = {
    "lift_session": ["date", "notes", "sets"], "bodyweight": ["date", "kg", "lb"], "measurement": ["date", "value", "unit"],
    "food_entry": ["date", "meal", "description", "kcal", "estimated", "protein_g", "carbs_g", "fat_g", "portion", "grams",
                   "servings"],
    "cardio_entry": ["date", "notes", "exercise", "minutes", "distance_km", "distance_mi", "incline_pct", "speed_kmh",
                     "speed_mph", "avg_hr", "machine_kcal"],
    "climb": ["date", "scale", "grade", "attempts", "completed"],
    "event": ["date", "word", "notes"], "number": ["date", "word", "value", "moment", "method", "notes"],
}


def fewest_of(name: str) -> dict:
    """The fewest arguments a call reaches its service with: a change of an entry needs its revision, without which it is
    answered with the entry as it stands (docs/rebirth.md, What a switched entry has)."""
    return {**REQUIRED.get(name, {}), **({"revision": 3} if name in ("edit_entry", "restore_entry", "delete_entry")
                                         else {})}


@pytest.mark.parametrize("name", OWN_SERVICE)
def test_every_argument_sent_reaches_the_service_and_no_other(http, monkeypatch, name):
    token = sign()
    whoami(http, token)
    account = one_user().id
    received = spy_on_services(monkeypatch)
    every = [{**REQUIRED.get(name, {}), **OPTIONAL_ARGUMENTS[name]}]
    if name == "edit_entry":  # an edit takes its own kind's fields: a call that mixes them is asked what it means
        every = [{"kind": kind, "entry_id": 7, "revision": 3, **{f: every[0][f] for f in fields}}
                 for kind, fields in EDITED.items()]
        assert {f for sent in every for f in sent} - {"kind", "entry_id"} == set(OPTIONAL_ARGUMENTS[name])
    set_switch(account, "log_delete")  # every function allowed, so every service is reached
    for sent in every:
        failed(http, token, name, sent)
        assert received.pop(name) == service_input(name, account, sent)
    fewest = fewest_of(name)
    failed(http, token, name, fewest)
    assert received[name] == service_input(name, account, fewest)  # what was not sent is left out


def test_writes_through_mcp_are_stored_as_by_claude(http):
    token = sign()
    ok(http, token, "log", {"kind": "lifts", "parts": squat_parts(100)})
    ok(http, token, "log", {"kind": "bodyweight", "details": {"kg": 80}})
    with db.session_scope() as session:
        assert [s.logged_by for s in session.scalars(select(LiftSession))] == ["claude"]
        assert [b.logged_by for b in session.scalars(select(Bodyweight))] == ["claude"]
    # A goal stores no author column; the service is told who sets it, which the spy test above checks.


def a_year_on(http, token: str) -> str:
    """A goal's target date one year after the person's today (inputs.md D15: at most 5 years on). Was 2099-01-01."""
    return (date.fromisoformat(whoami(http, token)["today"]) + timedelta(days=365)).isoformat()


def test_set_goal_passes_start_value_for_a_lift_with_nothing_logged(http):
    token = sign()
    goal = ok(http, token, "set_goal", {"kind": "lift", "exercise": "Back Squat", "target_value": 150,
                                        "target_date": a_year_on(http, token), "start_value": 100})
    assert goal["goal"]["start_value"] == 100 and goal["warnings"] == []


# ---------------------------------------------------------------- the library's own log lines

def test_the_library_logs_only_warnings_and_never_a_callers_tool_name(make_client, logs):
    client = make_client(auth_debug=True)
    token = sign()
    whoami(client, token)
    result = call(client, token, "zz-caller-chosen-tool")
    assert result["isError"] is True
    assert logging.getLogger("mcp").level == logging.WARNING
    assert "token verified" in logs.text  # Spotter's own debug lines still show
    assert "zz-caller-chosen-tool" not in logs.text and "Terminating session" not in logs.text
    assert not [r for r in logs.records if r.name.startswith("mcp") and r.levelno < logging.WARNING]
    logging.getLogger("mcp.server.streamable_http").warning("a library warning")
    assert "a library warning" in logs.text  # and the library's warnings still do


# ---------------------------------------------------------------- tools/mcp_call.py against a local server

class _Server:
    """A local HTTP server on 127.0.0.1 that answers every request with `answer(handler)`."""

    def __init__(self, answer):
        import http.server

        self.requests: list[dict] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802 - the library's name
                length = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(length)
                outer.requests.append(dict(self.headers))
                answer(self)

            do_GET = do_POST  # noqa: N815

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()


@pytest.fixture
def local_server():
    opened: list[_Server] = []

    def make(answer) -> _Server:
        server = _Server(answer)
        opened.append(server)
        return server

    yield make
    for server in opened:
        server.close()


def _reply(handler, status: int, body: dict | None = None, headers: dict | None = None):
    data = json.dumps(body).encode() if body is not None else b""
    handler.send_response(status)
    for k, v in (headers or {}).items():
        handler.send_header(k, v)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def _sent_token(handler) -> str:
    return handler.headers.get("Authorization", "").removeprefix("Bearer ")


LIVE_TOKEN = "eyJ.live-token-value-for-tests.sig"


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_mcp_call_refuses_a_redirect_and_never_asks_the_second_address(local_server, monkeypatch, capsys, code):
    tool = _mcp_call_module()
    second = local_server(lambda h: _reply(h, 200, {"jsonrpc": "2.0", "id": 1, "result": {"isError": False}}))
    first = local_server(lambda h: _reply(h, code, headers={"Location": second.url + "/mcp"}))
    monkeypatch.setenv("SPOTTER_TOKEN", LIVE_TOKEN)
    assert tool.main(["mcp_call.py", first.url + "/mcp", "whoami", "{}"]) == 1
    assert len(first.requests) == 1 and second.requests == []
    assert "Redirect refused" in capsys.readouterr().out


@pytest.mark.parametrize("where", ["result", "redirect location", "WWW-Authenticate", "JSON-RPC error"])
def test_mcp_call_never_prints_the_token_even_when_the_server_echoes_it(local_server, monkeypatch, capsys, where):
    def answer(h):
        token = _sent_token(h)
        if where == "result":
            _reply(h, 200, {"jsonrpc": "2.0", "id": 1, "result": {
                "isError": False, "structuredContent": {"echo": token}, "content": [{"type": "text", "text": token}]}})
        elif where == "redirect location":
            _reply(h, 302, headers={"Location": f"https://elsewhere.example/?t={token}"})
        elif where == "WWW-Authenticate":
            _reply(h, 401, headers={"WWW-Authenticate": f'Bearer error="invalid_token", error_description="{token}"'})
        else:
            _reply(h, 200, {"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": f"bad {token}"}})

    tool = _mcp_call_module()
    server = local_server(answer)
    monkeypatch.setenv("SPOTTER_TOKEN", LIVE_TOKEN)
    tool.main(["mcp_call.py", server.url, "whoami", "{}"])
    assert _sent_token_seen(server) == LIVE_TOKEN  # the server really had it to echo
    printed = capsys.readouterr()
    assert LIVE_TOKEN not in printed.out and LIVE_TOKEN not in printed.err
    assert tool.HIDDEN in printed.out


def _sent_token_seen(server: _Server) -> str:
    return server.requests[0].get("Authorization", "").removeprefix("Bearer ")


# ---------------------------------------------------------------- update_settings: Claude sets the time zone

def _local_dates(zone: str) -> set[str]:
    """Today in that zone. Read before and after a call, so a call that crosses midnight still matches."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    return {datetime.now(ZoneInfo(zone)).date().isoformat()}


def test_claude_sets_the_time_zone_and_the_note_goes(http, zoneless):
    token = sign()
    first = whoami(http, token)
    assert first["time_zone"] is None and "time_zone_note" in first
    before = _local_dates("Asia/Kolkata")
    result = ok(http, token, "update_settings", {"time_zone": "Asia/Kolkata"})
    after = whoami(http, token)
    assert result["time_zone"] == "Asia/Kolkata" and result["changed"] == ["time_zone"]
    assert result["today"] in before | _local_dates("Asia/Kolkata")
    assert after["time_zone"] == "Asia/Kolkata" and "time_zone_note" not in after
    assert after["today"] == result["today"]
    assert one_user().time_zone == "Asia/Kolkata"
    again = ok(http, token, "update_settings", {"time_zone": "Asia/Kolkata"})
    assert again["changed"] == []


@pytest.mark.parametrize("zone", ["IST", "+05:30", "UTC+5:30", "Kolkata"])
def test_an_abbreviation_or_an_offset_is_refused_with_a_fix(http, zoneless, zone):
    token = sign()
    whoami(http, token)
    result = call(http, token, "update_settings", {"time_zone": zone})
    assert result["isError"] is True
    error = result["structuredContent"]
    assert error["error"] in ("unknown_time_zone", "invalid_field") and error["fix"]
    assert result["content"][0]["text"] == compact(error)
    assert one_user().time_zone is None


def test_the_permission_switch_cannot_be_set_through_update_settings(http, monkeypatch):
    # By the schema: the only argument is time_zone.
    tools = registered_tools(http)
    schema = tools["update_settings"]["inputSchema"]
    assert "claude_can" not in schema["properties"] and set(schema["properties"]) == {
        "time_zone", "calorie_target_kcal", "target_sessions_per_week", "target_cardio_minutes_per_week",
        "add_back_exercise_kcal", "weight_unit", "distance_unit", "key",  # units.md decision 3
        "protein_target_g", "carbs_target_g", "fat_target_g",  # macros-and-asking.md P3
        "suggest_questions",  # figures-phase-1.md 1n
        "towards", "next_step", "detail", "missed"}  # first-chat.md A3, first-time-set-up.md 2
    assert not any("claude_can" in t["inputSchema"].get("properties", {})
                   for t in [*tools.values(), *tool_list(http, sign())])
    # And in practice: an extra claude_can is refused before the service (inputs.md D1: was dropped); the stored
    # switch is unchanged.
    token = sign()
    whoami(http, token)
    refused = failed(http, token, "update_settings", {"time_zone": "Europe/London", "claude_can": "log"})
    assert (refused["error"], refused["message"]) == ("invalid_field", "'claude_can' is not a field of update_settings.")
    assert one_user().claude_can == "log_delete" and whoami(http, token)["claude_can"] == "log_delete"  # is log_delete
    received = spy_on_services(monkeypatch)
    failed(http, token, "update_settings", {"time_zone": "Europe/London", "claude_can": "log"})
    assert "update_settings" not in received  # the service is never called


def test_one_persons_time_zone_never_changes_anothers(http, make_user):
    for subject in ("user_01ZONE_A", "user_01ZONE_B"):
        make_user(subject=subject, time_zone=None)
    a, b = sign(claims(sub="user_01ZONE_A")), sign(claims(sub="user_01ZONE_B"))
    whoami(http, a)
    whoami(http, b)
    ok(http, a, "update_settings", {"time_zone": "Asia/Kolkata"})
    other = whoami(http, b)
    assert other["time_zone"] is None and "time_zone_note" in other
    ok(http, b, "update_settings", {"time_zone": "America/New_York"})
    assert whoami(http, a)["time_zone"] == "Asia/Kolkata"
    assert whoami(http, b)["time_zone"] == "America/New_York"


# ---------------------------------------------------------------- the time zone is set by Claude, never on a page

ZONE_WORDS = re.compile(r"time[ _]zone|\bzone\b", re.IGNORECASE)
PAGE_WORDS = re.compile(r"settings page|settings link|links\.settings|/settings|\bpage\b|\bform\b", re.IGNORECASE)
NEGATION = re.compile(r"\b(never|not|no)\b|n't\b", re.IGNORECASE)
# Words that tell someone to do something there: a sentence naming a page and one of these sends a person to it.
ACTION_WORDS = re.compile(r"\b(set|sets|change|changes|turn|switch|type|enter|go|send|point|visit|open|ask)\b",
                          re.IGNORECASE)
# The one exception in Spotter: only the person can change what Claude may do, and only on the Settings page.
PAGE_SEND_EXCEPTION = mcp_server.NOT_ALLOWED_FIX


def sends_to_a_page(sentence: str) -> bool:
    return bool(PAGE_WORDS.search(sentence) and (ZONE_WORDS.search(sentence) or ACTION_WORDS.search(sentence))
                and not NEGATION.search(sentence))


def model_texts(client: TestClient, token: str) -> dict[str, str]:
    """Every text the calling model reads, by where it comes from."""
    init = rpc(client, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                      "clientInfo": {"name": "test", "version": "0"}}, token=token)
    texts = {"instructions": init.json()["result"]["instructions"]}
    for tool in tool_list(client, token):
        texts[f"list {tool['name']} description"] = tool["description"]
        for prop, spec in tool["inputSchema"].get("properties", {}).items():
            texts[f"list {tool['name']} inputSchema .{prop}"] = spec.get("description", "")
    for tool in registered_tools(client).values():  # in full, as its page in guide gives it
        texts[f"{tool['name']} description"] = tool["description"]
        for kind in ("inputSchema", "outputSchema"):
            schema = tool.get(kind) or {}  # log publishes no output schema (log-and-guide.md N6)
            for owner, obj in [("", schema), *schema.get("$defs", {}).items()]:
                for prop, spec in obj.get("properties", {}).items():
                    texts[f"{tool['name']} {kind} {owner}.{prop}"] = spec.get("description", "")
    for resource in rpc(client, "resources/list", token=token).json()["result"]["resources"]:
        texts[f"{resource['uri']} description"] = resource.get("description", "")
        texts[resource["uri"]] = read_resource(client, token, resource["uri"])["text"]
    who = whoami(client, token)  # an empty account with no zone: both notes, in the service's own words
    texts["whoami time_zone_note"] = who.get("time_zone_note", "")
    texts["whoami new_account_note"] = who.get("new_account_note", "")
    return texts


def sentences(text: str) -> list[str]:
    """Sentences, with markdown table cells and list items split apart and line breaks undone."""
    flat = " ".join(text.replace("|", "\n").split())
    return [s for s in re.split(r"(?<=[.!?:])\s+|\s-\s", flat) if s]


def test_the_page_check_allows_settings_mentioned_for_other_reasons():
    fine = ["The Settings page shows the same number.", "The Settings page: the person's account details.",
            "Never send the person to a page for it.", "Set the time zone with update_settings.",
            "The page for the session's day.", "Claude can delete when the person has allowed it in Settings."]
    caught = ["Ask the person their time zone and send them to the Settings page to set it.",
              "If whoami carries time_zone_note, point them to the Settings link.",
              "Ask their time zone and point them to links.settings.",
              "Ask the person to turn deleting on in the Settings page.",
              PAGE_SEND_EXCEPTION]
    for text in fine + caught:
        assert sends_to_a_page(text) is (text in caught), text


def set_switch(account: int, value: str) -> None:
    """Set the permission switch on the row directly, as the Settings page would."""
    with db.session_scope() as session:
        session.get(User, account).claude_can = value


# ---------------------------------------------------------------- the permission switch (stage 3)

# The contract's table: what each function needs, written out here, not read from NEEDS.
CONTRACT_NEEDS = {
    "whoami": "read", "list_exercises": "read", "get_progress": "read", "get_log": "read",
    "log": "log", "guide": "read",  # log-and-guide.md: log at log, guide a read
    "set_goal": "log", "update_settings": "log",
    "edit_entry": "log", "restore_entry": "log", "delete_entry": "log_delete",
    "find_food": "read", "save_food": "log",
    "get_trends": "read", "get_goals": "read",
    "import_entries": "log",
    "send_feedback": "log",  # feedback.md decision 3
    "set_look": "log",
    "save_routine": "log", "save_program": "log",  # routines.md decision 5; routines-and-programs.md R11
    "get_routines": "read",  # routines.md decision 7
    "what_is_logged": "read", "get_data": "read",  # data-on-request.md: two reads
}
ALLOWS = {"log": {"read", "log"}, "log_delete": {"read", "log", "log_delete"}}  # switch decision 1: two settings


def test_every_registered_function_has_a_level_and_every_level_a_function(http):
    registered = set(registered_tools(http))
    # OWNER_FUNCTIONS, the owner's three, are the owner's alone, at read, in no one else's list (trace.md 16,
    # feedback.md 8).
    # The five are no longer registered (log-and-guide.md, L6): in no list and with no level.
    # get_figures, a read, is the one function besides (docs/rebirth.md, Stage 10, the page a link opens).
    assert registered == set(mcp_server.NEEDS) | set(mcp_server.FIGURES_READS)
    assert mcp_server.FIGURES_READS == ("get_figures",) and "get_figures" in mcp_server.ALL_READS
    assert registered == {*CONTRACT_NEEDS, "get_figures"} == {*CALLABLE, "get_figures"}
    assert registered == set(REGISTERED) and not set(LOG_FUNCTIONS) & set(mcp_server.NEEDS)
    # And every name in the list is one of them, so none is offered without a level.
    assert {NAMED_AGAIN.get(t["name"], t["name"]) for t in tool_list(http, sign())} <= registered
    assert not hasattr(mcp_server, "RETIRING")
    assert mcp_server.NEEDS == CONTRACT_NEEDS


def test_a_function_without_a_level_stops_the_server_at_start(app_settings, monkeypatch):
    from app.auth import JwksTokenVerifier, UserinfoClient

    monkeypatch.delitem(mcp_server.NEEDS, "get_log")
    with pytest.raises(RuntimeError, match="get_log"):
        mcp_server.build_server(app_settings, JwksTokenVerifier(app_settings), UserinfoClient(app_settings))


@pytest.mark.parametrize("level", ["log", "log_delete"])
def test_the_switch_gates_every_function_as_the_contract_says(http, monkeypatch, level):
    token = sign()
    whoami(http, token)
    account = one_user().id
    set_switch(account, level)
    received = spy_on_services(monkeypatch)
    for name in OWN_SERVICE:  # log and guide by both settings: tests/test_log_and_guide.py
        received.pop(name, None)
        error = failed(http, token, name, fewest_of(name))
        if CONTRACT_NEEDS[name] in ALLOWS[level]:
            assert error["error"] == "spy" and name in received, (level, name)  # the service ran
        else:
            assert name not in received, (level, name)  # refused before the service
            assert error == {"error": "not_allowed", "message": mcp_server.NOT_ALLOWED_MESSAGES[level],
                             "fix": "The person can change what the assistant may do on the Settings page.",
                             "links": {"settings": links.page("settings")}}, (level, name)


def test_a_refused_write_writes_nothing_and_leaves_a_call_log_row(http):
    token = sign()
    logged = ok(http, token, "log", {"kind": "lifts", "parts": squat_parts(100)})
    account = one_user().id
    set_switch(account, "log")  # switch decision 14: the one refused write is delete_entry at log
    result = call(http, token, "delete_entry", {"kind": "lift_session", "entry_id": logged["id"]})
    assert result["isError"] is True and result["structuredContent"]["error"] == "not_allowed"
    assert result["content"][0]["text"] == compact(result["structuredContent"])
    assert sessions_logged() == 1
    with db.session_scope() as session:
        assert session.get(LiftSession, logged["id"]).deleted_at is None
        row = session.scalars(select(CallLog).order_by(CallLog.id.desc())).first()
        assert (row.function, row.ok, row.error_code, row.user_id) == ("delete_entry", False, "not_allowed", account)


def test_delete_is_refused_at_log_and_the_entry_stays(http):
    token = sign()
    logged = ok(http, token, "log", {"kind": "bodyweight", "details": {"kg": 80}})
    set_switch(one_user().id, "log")  # switch decision 2: a new account starts at log_delete
    error = failed(http, token, "delete_entry", {"kind": "bodyweight", "entry_id": logged["id"]})
    assert error["error"] == "not_allowed" and error["message"] == "This account lets the assistant read and log, not delete."
    with db.session_scope() as session:
        assert session.get(Bodyweight, logged["id"]).deleted_at is None
    set_switch(one_user().id, "log_delete")
    assert "error" not in services.set_delete_in_chat(one_user().id, "chat")  # 2026-12-15, delete by link: chat mode
    preview = ok(http, token, "delete_entry", as_it_is("bodyweight", logged["id"]))  # switch decision 7
    assert ok(http, token, "delete_entry", as_it_is("bodyweight", logged["id"], confirm=preview["confirm"]))["deleted"] \
        is True
    assert ok(http, token, "restore_entry", as_it_is("bodyweight", logged["id"]))["restored"] is True


def test_an_unknown_switch_value_counts_as_log():  # switch decision 4: was read
    assert mcp_server.level_of("everything") == "log" and mcp_server.level_of(None) == "log"
    assert mcp_server.level_of("read") == "log"
    assert mcp_server.not_allowed("delete_entry", "everything")["error"] == "not_allowed"
    assert mcp_server.not_allowed("log", "everything") is None
    assert mcp_server.not_allowed("whoami", "everything") is None


def test_every_function_that_can_write_over_delete_or_send_says_so_and_no_other_does(http):
    hints = {t["name"]: t["annotations"]["destructiveHint"] for t in tool_list(http, sign())}
    assert {name for name, destructive in hints.items() if destructive} == {
        "delete_entry", "edit_entry", "restore_entry", "set_goal", "save_routine", "save_program", "save_food",
        "update_settings", "set_look", "send_feedback"}


def test_whoami_explains_the_two_switch_values(http):  # switch decisions 1 and 17: was three
    schema = registered_tools(http)["whoami"]["outputSchema"]
    text = schema["properties"]["claude_can"]["description"]
    for word in ("log_delete (the default)", "log:", "delete_entry"):
        assert word in text
    assert "read" not in text


def test_the_instructions_say_what_to_do_on_not_allowed_and_how_to_look_back():
    text = agent_text.INSTRUCTIONS
    assert "not_allowed" in text and "do not retry" in text and "read_log" in text


# ---------------------------------------------------------------- the write limit reaches Claude

def test_too_many_writes_reaches_claude_as_an_error_with_the_wait(http, monkeypatch):
    refusal = {"error": "too_many_writes", "message": "120 writes in the last 10 minutes.",
               "fix": "Wait 4 minutes, then retry.", "wait_minutes": 4}
    monkeypatch.setattr(services, "log_lifts", lambda *a, **k: refusal)
    result = call(http, sign(), "log", {"kind": "lifts", "parts": squat_parts(100)})
    assert result["isError"] is True and result["structuredContent"] == refusal
    with db.session_scope() as session:
        row = session.scalars(select(CallLog)).one()
        assert (row.ok, row.error_code) == (False, "too_many_writes")


# ---------------------------------------------------------------- get_log's days are published with their range

def test_get_log_publishes_the_days_range(http):
    days = {t["name"]: t["inputSchema"] for t in tool_list(http, sign())}["read_log"]["properties"]["days"]
    assert (days["minimum"], days["maximum"]) == (1, 14)


def test_the_write_limit_counts_the_same_names_the_switch_gates_as_writes():
    # The services count call-log rows by function name; every write Claude can make must be among them.
    writes = {name for name, level in mcp_server.NEEDS.items() if level != "read"}
    # Besides them, only the web's own writes, which no function makes (delete account), and the five's names: no
    # longer registered (L6), they stay in the write tuple for the web's own call rows.
    assert writes <= set(services.WRITE_FUNCTIONS)
    assert set(services.WRITE_FUNCTIONS) - writes <= {"delete_account", *LOG_FUNCTIONS}
    assert not {"add_sample_data", "remove_sample_data"} & set(services.WRITE_FUNCTIONS)   # decision 7


# ---------------------------------------------------------------- food: the tag is the server's (stage 4)

FULL_ENTRY = {"description": "Roti", "meal": "lunch", "kcal": 240.0, "estimated": True, "saved_food_id": 7,
              "servings": 2.0, "usda_fdc_id": 1234, "grams": 80.0}


def all_properties(schema: dict) -> set[str]:
    """Every argument name in an input schema, nested ones included."""
    found = set(schema.get("properties", {}))
    for nested in schema.get("$defs", {}).values():
        found |= set(nested.get("properties", {}))
    return found


def test_source_is_an_argument_nowhere(http):
    """But for import_entries', which names the app the rows came from (docs/rebirth.md, Stage 9, package P1): it is no
    food's tag."""
    for tool in registered_tools(http).values():
        assert ("source" in all_properties(tool["inputSchema"])) is (tool["name"] == "import_entries"), tool["name"]


@pytest.mark.parametrize("entry, looked_up", [
    (FULL_ENTRY, []), ({"description": "Dal"}, []), ({"saved_food_id": 7, "servings": 2.0}, []),
    ({"usda_fdc_id": 1234, "grams": 80.0}, [1234])],
    ids=["every field", "description only", "a saved food with no description", "a usda food with no description"])
def test_every_food_entry_field_sent_reaches_the_service_and_no_other(make_client, monkeypatch, entry, looked_up):
    """A USDA food is looked up before the lock and handed on (docs/rebirth.md, Stage 10, fewer calls)."""
    from .test_usda import KEY, banana, fake

    fake(monkeypatch, banana(1234, shape="food"))
    http = make_client(usda_api_key=KEY)
    token = sign()
    whoami(http, token)
    account = one_user().id
    received = spy_on_services(monkeypatch)
    failed(http, token, "log", {"kind": "food", "details": {"entries": [entry, {"description": "Tea", "kcal": 40}]}})
    given, told = received["log_food"]
    assert given == (account, {"entries": [entry, {"description": "Tea", "kcal": 40.0}]}, "claude")
    assert list(told) == ["foods"] and list(told["foods"]) == looked_up


def test_a_source_sent_by_the_caller_never_reaches_the_service(http, monkeypatch):
    token = sign()
    whoami(http, token)
    received = spy_on_services(monkeypatch)
    entries = {"entries": [{"description": "Dal", "kcal": 180, "source": "usda"}]}
    # inputs.md D1: refused, both of them, where they were dropped before; the service is never called. Through log
    # (L6), one a call: a field log does not take is refused before the kind's own model reads the entries.
    top = failed(http, token, "log", {"kind": "food", "details": {"entries": [{"description": "Dal", "kcal": 180}]},
                                      "source": "you_said"})
    inner = failed(http, token, "log", {"kind": "food", "details": entries})
    assert [p["message"] for p in top["errors"] + inner["errors"]] == [
        "'source' is not a field of write_log.", "details.entries[0]: 'source' is not a field of a food entry."]
    assert "log_food" not in received


def food_call(entries: list[dict]) -> dict:
    """A log call of kind food with these entries (log-and-guide.md)."""
    return {"kind": "food", "details": {"entries": entries}}


def food_tags(result: dict) -> list[tuple[str, float, bool]]:
    return [(e["source"], e["kcal"], e["estimated"]) for e in result["entries"]]


def test_a_stated_number_is_you_said_and_a_worked_out_one_is_claude_estimate(http):
    token = sign()
    stated = ok(http, token, "log", food_call([{"description": "Dal", "kcal": 180}]))
    assert food_tags(stated) == [("you_said", 180, False)] and "note" not in stated
    guessed = ok(http, token, "log", food_call([{"description": "2 rotis", "kcal": 240, "estimated": True,
                                            "portion": "2"}]))
    assert food_tags(guessed) == [("claude_estimate", 240, True)]
    assert "estimate" in guessed["note"] and guessed["day"]["estimated_kcal"] == 240


def test_a_saved_food_by_id_is_tagged_saved_food_with_the_apps_number(http):
    token = sign()
    roti = ok(http, token, "save_food", {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120})
    logged = ok(http, token, "log", food_call([{"description": "Rotis", "saved_food_id": roti["id"], "servings": 2}]))
    [entry] = logged["entries"]
    assert (entry["source"], entry["kcal"], entry["estimated"]) == ("saved_food", 240, False)
    assert (entry["saved_food_id"], entry["servings"]) == (roti["id"], 2)


@pytest.mark.parametrize("ids", [{"saved_food_id": 1, "servings": 1}, {"usda_fdc_id": 1234, "grams": 100}],
                         ids=["saved food", "usda food"])
def test_a_number_with_an_id_is_refused_through_mcp(http, ids):
    token = sign()
    if "saved_food_id" in ids:
        ids = {**ids, "saved_food_id": ok(http, token, "save_food", {"name": "Roti", "serving_label": "1 roti",
                                                                     "kcal_per_serving": 120})["id"]}
    result = call(http, token, "log", food_call([{"description": "Roti", "kcal": 300, **ids}]))
    assert result["isError"] is True
    error = result["structuredContent"]
    assert error["error"] == "invalid_field" and "app supplies the number" in error["fix"]
    assert result["content"][0]["text"] == compact(error)


def test_a_meal_left_out_is_picked_by_the_server_not_asked(http):
    entry = ok(http, sign(), "log", food_call([{"description": "Dal", "kcal": 180}]))["entries"][0]
    assert entry["meal"] in ("breakfast", "lunch", "dinner", "snack")


def test_the_tag_rule_and_the_meal_rule_are_in_the_instructions():
    text = agent_text.INSTRUCTIONS
    for words in ("estimated false", "estimated true, always", "say in your reply that it is an estimate",
                  "by its id with servings or grams, and no kcal", "you may estimate, and must say so",
                  "Never ask which meal"):
        assert words in text, words


def test_can_and_cant_states_the_tags_the_cardio_formula_and_the_food_tables():
    text = " ".join(CAN_AND_CANT.read_text(encoding="utf-8").split())
    for words in ("`you_said`", "`claude_estimate`", "`saved_food`", "`usda`", "04:00 to 11:00 breakfast", "otherwise snack (22:00 to 04:00",
                  "MET x 3.5 x body weight in kg / 200 x minutes",
                  "Calorie estimates use MET values from the 2024 Adult Compendium of Physical Activities "
                  "(CC BY-NC-ND 4.0).",
                  "With no weigh-in there is no estimate", "USDA FoodData Central", "IFCT 2017 and INDB",
                  "not openly licensed", "`net_kcal`"):
        assert words in text, words


PHOTO_LINE = ("Spotter never receives a photo. The assistant reads a photo of a meal and sends its foods as words and "
              "numbers, as estimates with their portions.")


def test_can_and_cant_states_the_macros_the_portion_the_meal_and_the_photo_line():
    """macros-and-asking.md: food's macros and their mark, the portion asked before an estimate, the saved meal, the three
    daily goals as settings, and the photo line word for word."""
    text = " ".join(CAN_AND_CANT.read_text(encoding="utf-8").split())
    assert PHOTO_LINE in text
    for words in ("`protein_g`, `carbs_g` and `fat_g`", "never 0 g", "`macros_estimated`",
                  "left out, they count as the assistant's estimate", "An estimate needs `portion`",
                  "the fix says to ask the person once", "`save_food` with `items` saves a meal of 2 to 30 foods",
                  "never an estimate", "logged by its id with servings, as one saved food", "`protein_target_g`",
                  "`carbs_target_g`", "`fat_target_g`", "set with `update_settings`", "`entries_without`"):
        assert words in text, words


def test_a_cardio_estimate_names_the_compendium(http):
    token = sign()
    ok(http, token, "log", {"kind": "bodyweight", "details": {"kg": 80}})
    result = ok(http, token, "log", {"kind": "cardio", "parts": [{"movement": "Treadmill Walk", "minutes": 30}]})
    assert "Compendium" in result["estimate"]["source"]
    assert result["estimate"]["weight_kg"] == 80


def test_the_real_results_include_the_null_cases_and_the_filled_ones(http, zoneless):
    seen = {name: [r for r, _ in results] for name, results in every_result(http, sign()).items()}
    days = [r["day"] for r in seen["log_food"]]
    assert any(d["target_kcal"] is None and d["remaining_kcal"] is None and d["net_kcal"] is None for d in days)
    assert any(d["target_kcal"] == 2200 and d["remaining_kcal"] is not None and d["net_kcal"] is not None
               for d in days)
    assert any(r["estimate"] is None and r["note"] for r in seen["log_cardio"])  # no weigh-in yet
    assert any(r["estimate"] is not None and r["pace"] is not None for r in seen["log_cardio"])
    assert any(r["usda"] is None and r["usda_note"] for r in seen["find_food"])  # no USDA key in the tests
    assert any(r["saved"] for r in seen["find_food"])
    assert [r["created"] for r in seen["save_food"]] == [True, False, True]  # the third a meal
    assert any(r["food"]["items"] for r in seen["save_food"]) and any(r["day"].get("macros") for r in seen["log_food"])
    assert any("cardio" in r for r in seen["get_progress"])
    trends = seen["get_trends"]
    for block in ("bodyweight", "calories", "maintenance"):
        assert any(r[block] is None for r in trends) and any(r[block] is not None for r in trends), block
    assert any(r["maintenance_note"] for r in trends)
    assert any(r["bodyweight"]["rate_window"] is not None for r in trends if r["bodyweight"])
    assert any(r["closed"] for r in seen["get_goals"]) and any(not r["goals"] for r in seen["get_goals"])
    closed = [g for r in seen["get_goals"] for g in r["closed"]]
    assert len(closed) >= 2 and not any("is_sample" in g for g in closed)
    # Decision 3: no result of any function carries a sample field or a word of sample data.
    for name, results in seen.items():
        for r in results:
            assert "sample" not in json.dumps(r).casefold(), name


# ---------------------------------------------------------------- update_settings: null clears a target

TARGETS = {"calorie_target_kcal": 2200, "target_sessions_per_week": 4, "target_cardio_minutes_per_week": 150}


def stored_targets() -> dict:
    row = one_user()
    return {field: getattr(row, field) for field in TARGETS}


@pytest.mark.parametrize("field", sorted(TARGETS))
def test_a_target_sent_as_null_is_cleared_and_one_left_out_is_kept(http, field):
    token = sign()
    ok(http, token, "update_settings", TARGETS)
    assert stored_targets() == TARGETS
    cleared = ok(http, token, "update_settings", {field: None})
    assert cleared["changed"] == [field] and "cleared" in cleared["summary"]
    assert stored_targets() == {**TARGETS, field: None}  # only that one: the others were left out, and kept


def test_a_saved_food_saved_again_with_its_grams_left_out_keeps_them(http):
    token = sign()
    roti = {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}
    assert ok(http, token, "save_food", {**roti, "grams_per_serving": 40})["food"]["grams_per_serving"] == 40
    again = ok(http, token, "save_food", {**roti, "kcal_per_serving": 125})
    assert (again["food"]["kcal_per_serving"], again["food"]["grams_per_serving"]) == (125, 40)


def test_leaving_every_target_out_changes_nothing(http):
    token = sign()
    ok(http, token, "update_settings", TARGETS)
    result = call(http, token, "update_settings", {})
    assert result["structuredContent"]["error"] == "nothing_to_change"
    assert stored_targets() == TARGETS


def test_a_null_reaches_the_service_and_a_missing_field_does_not(http, monkeypatch):
    token = sign()
    whoami(http, token)
    received = spy_on_services(monkeypatch)
    failed(http, token, "update_settings", {"calorie_target_kcal": None, "add_back_exercise_kcal": None})
    assert received["update_settings"][0][1] == {"calorie_target_kcal": None, "add_back_exercise_kcal": None}
    failed(http, token, "update_settings", {"time_zone": None, "target_sessions_per_week": 3})
    assert received["update_settings"][0][1] == {"target_sessions_per_week": 3}  # the time zone stays as before


def test_a_null_add_back_is_refused_by_the_service_with_its_fix(http):
    token = sign()
    ok(http, token, "update_settings", {"add_back_exercise_kcal": True})
    error = failed(http, token, "update_settings", {"add_back_exercise_kcal": None})
    assert error["error"] == "invalid_field" and "true or false" in error["fix"]
    assert one_user().add_back_exercise_kcal is True


def test_the_targets_say_null_clears_them_and_publish_no_default(http):
    schema = registered_tools(http)["update_settings"]["inputSchema"]
    for field in TARGETS:
        assert "null clears it" in schema["properties"][field]["description"]
        assert "default" not in schema["properties"][field]
    assert not schema.get("required")


# ---------------------------------------------------------------- which activity, which entry

CARDIO_WORDS = ("When the person's words fit more than one activity", "more than 7 km/h is a run, otherwise a walk",
                "with nothing to go on, the walk", "Say in your reply which one was taken", "edit_entry",
                "Never ask first")
DELETE_WORDS = ("Delete only the entry the person named", "ask which first", "never call delete_entry on a guess",
                "At once: notes, events (by about), on \"undo that\" all of that log.",  # 2026-12-28, undo that
                "Else show the person the entry and its link",
                "Say what was deleted and that restore_entry brings it back")  # switch decision 15: the new rule
# 2026-12-15, the owner's yes (delete by link): the first call shows the entry and its link, not "returns the entry".


def test_the_instructions_say_log_the_activity_dont_ask_and_never_delete_on_a_guess():
    for words in CARDIO_WORDS + DELETE_WORDS:
        assert words in agent_text.INSTRUCTIONS, words


def test_log_cardio_and_delete_entry_carry_the_same_rules(http):
    tools = registered_tools(http)
    # log_cardio is no longer registered (L6): its exercise words, which guide cardio gives as a part's movement.
    exercise = mcp_schemas.CARDIO_EXERCISE_DESCRIPTION
    for words in CARDIO_WORDS:
        assert words in exercise, words
    delete = tools["delete_entry"]["description"]
    # 2026-12-15, delete by link: "in two calls" gave way to the link the preview carries by default
    for words in DELETE_WORDS + ("By default it carries links.delete", "With no confirm, nothing is deleted"):
        assert words in delete, words


# ---------------------------------------------------------------- edit_entry: null clears a cardio extra

CARDIO_EXTRAS = {"distance_km": 5.0, "incline_pct": 2.0, "avg_hr": 150, "machine_kcal": 300, "notes": "Hard"}


def cardio_now(entry_id: int) -> dict:
    return services.get_entry(one_user().id, "cardio_entry", entry_id)["entry"]


@pytest.fixture
def cardio(http) -> tuple[str, int]:
    """A token and one cardio entry with every extra set."""
    token = sign()
    notes, distance = CARDIO_EXTRAS["notes"], CARDIO_EXTRAS["distance_km"]
    details = {k: v for k, v in CARDIO_EXTRAS.items() if k not in ("notes", "distance_km")}
    entry = ok(http, token, "log", {"kind": "cardio", "parts": [{"movement": "Treadmill Run", "minutes": 30,
                                                                 "distance_km": distance}],
                                    "details": details, "notes": notes})
    return token, entry["id"]


@pytest.mark.parametrize("field", sorted(CARDIO_EXTRAS))
def test_a_cardio_extra_sent_as_null_is_cleared_and_the_rest_are_kept(http, cardio, field):
    token, entry_id = cardio
    before = cardio_now(entry_id)
    result = ok(http, token, "edit_entry", as_it_is("cardio_entry", entry_id, **{field: None}))
    assert field in result["changed"]
    after = cardio_now(entry_id)
    assert after[field] in (None, "")  # notes clear to empty text
    for other in set(CARDIO_EXTRAS) - {field}:
        if not (field == "distance_km" and other == "speed_kmh"):
            assert after[other] == before[other], other


def test_a_null_speed_is_worked_out_from_distance_and_minutes(http):
    token = sign()
    entry_id = ok(http, token, "log", {"kind": "cardio", "parts": [{"movement": "Treadmill Run", "minutes": 30}],
                                       "details": {"speed_kmh": 9}})["id"]
    ok(http, token, "edit_entry", as_it_is("cardio_entry", entry_id, distance_km=5))
    assert cardio_now(entry_id)["speed_kmh"] == 9  # the stated speed is kept
    result = ok(http, token, "edit_entry", as_it_is("cardio_entry", entry_id, speed_kmh=None))
    assert result["changed"] == ["speed_kmh"]
    assert cardio_now(entry_id)["speed_kmh"] == pytest.approx(5.0 / 30 * 60, abs=0.01)  # 10 km/h, from the distance


def test_fields_left_out_of_a_cardio_edit_are_untouched(http, cardio):
    token, entry_id = cardio
    before = cardio_now(entry_id)
    ok(http, token, "edit_entry", as_it_is("cardio_entry", entry_id, minutes=40))
    after = cardio_now(entry_id)
    assert {k: after[k] for k in CARDIO_EXTRAS} == {k: before[k] for k in CARDIO_EXTRAS}


def test_a_cardio_edit_with_nothing_sent_is_nothing_to_change(http, cardio):
    token, entry_id = cardio
    error = failed(http, token, "edit_entry", as_it_is("cardio_entry", entry_id))
    assert error["error"] == "nothing_to_change"


def test_edit_nulls_reach_the_service_only_for_the_cardio_extras_and_notes(http, monkeypatch):
    token = sign()
    whoami(http, token)
    received = spy_on_services(monkeypatch)
    nulls = {name: None for name in ("distance_km", "incline_pct", "speed_kmh", "avg_hr", "machine_kcal", "notes")}
    failed(http, token, "edit_entry", {"kind": "cardio_entry", "entry_id": 7, "revision": 3, **nulls,
                                       "kcal": None, "meal": None, "date": None, "minutes": None})
    assert received["edit_entry"][0][3] == {"revision": 3, **nulls}  # food's fields, date and minutes sent as null are not passed


def test_the_cardio_extras_say_what_null_does_and_publish_no_default(http):
    props = registered_tools(http)["edit_entry"]["inputSchema"]["properties"]
    for name in ("distance_km", "incline_pct", "avg_hr", "machine_kcal"):
        assert "null clears it" in props[name]["description"] and "default" not in props[name], name
    assert "null works it out from distance and minutes" in props["speed_kmh"]["description"]
    assert "null clears them" in props["notes"]["description"]
    assert all("default" not in props[n] for n in ("speed_kmh", "notes"))


# ================================================================ stage 5: goals and trends

SITE = "https://spotter.example.app"

# The contract's shapes, key for key. Each model's published fields must be exactly these.
GOAL_NUMBER_KEYS = {"goal_id", "label", "kind", "exercise", "measurement_kind", "distance_km", "unit", "start_value",
                    "start_date", "direction", "target_value", "target_date", "latest", "status", "needed_per_week",
                    "actual_per_week", "projected_date", "projected_range", "projected_note", "projection", "note",
                    "should_be_today", "ahead_by", "days_ahead", "vs_plan", "plan_line"}
# The plan line's five fields (stage 6, E1): optional with a null default, so a result without them validates.
PLAN_LINE_KEYS = {"should_be_today", "ahead_by", "days_ahead", "vs_plan", "plan_line"}
# What a goal of one kind alone has (figures-phase-2, 2j): in the shape, and on no goal of another kind.
KIND_KEYS = {"at_weight_kg", "scale", "grade", "latest_grade"}
CONTRACT_KEYS = {
    "GetTrendsResult": {"today", "bodyweight", "calories", "sessions", "cardio", "maintenance", "maintenance_note",
                        "how", "summary", "links", "note"},
    "BodyweightTrends": {"now", "now_on", "rate_per_week", "rate_window", "weigh_ins_28d", "series"},
    "RateWindow": {"from", "to", "days", "weighed"},
    "WeighedDay": {"date", "kg"},  # the weight is what the scale said: nothing in it is smoothed
    "CaloriesTrends": {"avg_7d", "days_logged_7d", "avg_28d", "days_logged_28d", "estimated_share_pct_28d",
                       "target_kcal", "target_left_out"},  # first-time-set-up.md: a target said only when asked for
    "SessionsTrends": {"this_week", "target_per_week", "per_week_4w", "target_left_out"},
    "CardioTrends": {"minutes_this_week", "target_minutes", "minutes_per_week_4w", "target_left_out"},
    "Maintenance": {"kcal", "intake_avg_kcal", "weight_change_kg", "days_logged", "window_days", "from", "to"},
    "TrendsLinks": {"progress", "goals", "settings"},
    "GetGoalsResult": {"today", "goals", "limits", "closed", "how", "summary", "links"},
    "ClosedGoal": {"goal_id", "label", "kind", "status", "closed_at", "target_value", "target_date"},
    "GoalNumbers": GOAL_NUMBER_KEYS | KIND_KEYS,
}
# Of the new shapes, only the top-level note is ever left out, and what says a target was.
OPTIONAL_KEYS = {"GetTrendsResult": {"note"}, "GetGoalsResult": {"limits"}, "GoalNumbers": PLAN_LINE_KEYS | KIND_KEYS | {"projected_range", "projected_note"},
                 **dict.fromkeys(("CaloriesTrends", "SessionsTrends", "CardioTrends"), {"target_left_out"})}


def numbers(goal_id: int, kind: str, label: str, unit: str, line: bool = True, **which) -> dict:
    """One goal's numbers in the contract's shape: with a trend line, or with too few points for one."""
    projection = {"slope_per_week": -0.3, "projected": 76.2, "status": "on track", "points_used": 4, "latest": 79.1,
                  "weeks_left": 8.0, "needed_per_week": -0.26, "projected_date": "2027-01-02"}
    return {"goal_id": goal_id, "label": label, "kind": kind, "exercise": which.get("exercise"),
            "measurement_kind": which.get("measurement_kind"), "distance_km": which.get("distance_km"), "unit": unit,
            "start_value": 80.0, "start_date": "2026-11-01", "direction": "down", "target_value": 77.0,
            "target_date": "2027-01-05", "latest": 79.1 if line else None,
            "status": "on track" if line else "not enough data", "needed_per_week": -0.26 if line else None,
            "actual_per_week": -0.3 if line else None, "projected_date": "2027-01-02" if line else None,
            "projection": projection if line else None,
            "note": None if line else "A line needs 4 points in the last 6 weeks; there is 1.", "revision": 1}


EVERY_KIND = [
    numbers(1, "lift", "Back Squat 100 kg", "kg", exercise="Back Squat"),
    numbers(2, "bodyweight", "Body weight 75 kg", "kg"),
    numbers(3, "measurement", "Waist 80 cm", "cm", measurement_kind="waist"),
    numbers(4, "cardio_best", "Outdoor Run 5 km in 28:00", "min", line=False, exercise="Outdoor Run", distance_km=5.0),
]
TRENDS_LINKS = {"progress": f"{SITE}/progress", "goals": f"{SITE}/goals", "settings": f"{SITE}/settings"}
TRENDS_EMPTY = {
    "today": "2026-11-10", "bodyweight": None, "calories": None,
    "sessions": {"this_week": 0, "target_per_week": None, "per_week_4w": 0.0},
    "cardio": {"minutes_this_week": 0.0, "target_minutes": None, "minutes_per_week_4w": 0.0},
    "maintenance": None, "maintenance_note": "Needs food logged on 14 more of the last 21 days.",
    "how": "How.", "summary": "Nothing logged yet.", "links": TRENDS_LINKS,
}
TRENDS_NO_RATE = {
    **TRENDS_EMPTY,
    "bodyweight": {"now": 80.2, "now_on": "2026-11-10", "rate_per_week": None, "rate_window": None, "weigh_ins_28d": 1,
                   "series": [{"date": "2026-11-10", "kg": 80.2}]},
    "calories": {"avg_7d": None, "days_logged_7d": 0, "avg_28d": 2100, "days_logged_28d": 3,
                 "estimated_share_pct_28d": 0.0, "target_kcal": None},
    "maintenance_note": "Needs weigh-ins in the last 7 days and around 21 days ago.",
    "note": "The rate needs a weigh-in dated 14 to 42 days ago.",
}
TRENDS_FULL = {
    "today": "2026-11-10",
    "bodyweight": {"now": 79.0, "now_on": "2026-11-10", "rate_per_week": -0.31,
                   "rate_window": {"from": "2026-10-13", "to": "2026-11-10", "days": 28, "weighed": 28}, "weigh_ins_28d": 28,
                   "series": [{"date": "2026-11-09", "kg": 79.2}, {"date": "2026-11-10", "kg": 79.0}]},
    "calories": {"avg_7d": 2190, "days_logged_7d": 7, "avg_28d": 2205, "days_logged_28d": 28,
                 "estimated_share_pct_28d": 21.5, "target_kcal": 2200},
    "sessions": {"this_week": 3, "target_per_week": 4, "per_week_4w": 3.2},
    "cardio": {"minutes_this_week": 85.0, "target_minutes": 150, "minutes_per_week_4w": 83.8},
    "maintenance": {"kcal": 2530, "intake_avg_kcal": 2205, "weight_change_kg": -0.9, "days_logged": 21,
                    "window_days": 21, "from": "2026-10-21", "to": "2026-11-10"},
    "maintenance_note": None, "how": "How.", "summary": "Down 0.31 kg a week.",
    "links": TRENDS_LINKS,
}
GOALS_EMPTY = {"today": "2026-11-10", "goals": [], "closed": [], "how": "How.",
               "summary": "No goals yet.", "links": {"goals": f"{SITE}/goals"}}
GOALS_FULL = {
    **GOALS_EMPTY, "goals": EVERY_KIND,
    "closed": [{"goal_id": 9, "label": "Bench Press 80 kg", "kind": "lift", "status": "dropped",
                "closed_at": "2026-11-01T10:00:00+00:00", "target_value": 80.0, "target_date": "2027-02-01",
                "revision": 2}],
    "summary": "Four open goals.",
}


def goal_row(n: dict) -> dict:
    """The stored goal behind a goal's numbers, as set_goal returns it."""
    return {"id": n["goal_id"], "kind": n["kind"], "exercise_id": 3 if n["exercise"] else None,
            "exercise": n["exercise"], "measurement_kind": n["measurement_kind"], "distance_km": n["distance_km"],
            "unit": n["unit"], "start_value": n["start_value"], "start_date": n["start_date"],
            "direction": n["direction"], "target_value": n["target_value"], "target_date": n["target_date"],
            "status": "open", "text": "", "created_at": "2026-11-01T10:00:00+00:00",
            "updated_at": "2026-11-01T10:00:00+00:00", "closed_at": None, "revision": n["revision"]}


def set_goal_result(n: dict) -> dict:
    return {"kind": "goal", "id": n["goal_id"], "goal": goal_row(n), "progress": n, "warnings": [],
            "links": {"goals": f"{SITE}/goals"}}


NEW_SHAPES = [("get_trends", TRENDS_EMPTY), ("get_trends", TRENDS_NO_RATE), ("get_trends", TRENDS_FULL),
              ("get_goals", GOALS_EMPTY), ("get_goals", GOALS_FULL),
              *[("set_goal", set_goal_result(n)) for n in EVERY_KIND]]
NEW_SHAPE_IDS = ["trends empty", "trends without a rate", "trends full", "goals empty", "goals full",
                 *[f"set_goal {n['kind']}" for n in EVERY_KIND]]


def test_the_new_models_have_exactly_the_contracts_keys():
    from app import mcp_schemas

    for name, keys in CONTRACT_KEYS.items():
        model = getattr(mcp_schemas, name)
        assert wire_fields(model) == keys, name
        required = {f.alias or n for n, f in model.model_fields.items() if f.is_required()}
        assert required == keys - OPTIONAL_KEYS.get(name, set()), name
    assert "note" not in wire_fields(RESULTS["get_log"]) and "note" not in wire_fields(RESULTS["get_goals"])
    fields = RESULTS["get_progress"].model_fields
    assert "note" in wire_fields(RESULTS["get_progress"]) and not fields["note"].is_required()


@pytest.mark.parametrize("name, result", NEW_SHAPES, ids=NEW_SHAPE_IDS)
def test_the_contracts_shapes_validate_with_their_nulls_and_nothing_else_does(name, result):
    model = RESULTS[name]
    model.model_validate(result)
    with pytest.raises(ValueError):
        model.model_validate({**result, "surprise": 1})
    # An amount for each day and words kept as a note have no goal of their own (one-way-in.md): set_goal's three may be left out.
    may_go = {"note"} | ({"id", "goal", "progress"} if name == "set_goal" else set())
    for key in set(result) & may_go:
        model.model_validate({k: v for k, v in result.items() if k != key})
    for key in set(result) - may_go:
        with pytest.raises(ValueError):
            model.model_validate({k: v for k, v in result.items() if k != key})


@pytest.mark.parametrize("name, result", [
    ("get_log", {"from": "2026-11-10", "to": "2026-11-10", "days": [], "summary": "s",
                 "totals": {"sessions": 0, "weigh_ins": 1, "measurements": 0, "food_entries": 0, "cardio_entries": 0},
                 "links": {"day": f"{SITE}/day/2026-11-10", "progress": f"{SITE}/progress"}}),
    ("get_progress", {"today": "2026-11-10", "lifts": [], "goals": EVERY_KIND,
                      "how": "How.", "links": {"progress": f"{SITE}/progress"}, "note": "No lift sessions logged yet."}),
], ids=["get_log", "get_progress"])
def test_a_read_refuses_the_old_sample_fields(name, result):
    """Decision 3: includes_sample and the sample note are gone from the results; a result that sent them fails."""
    RESULTS[name].model_validate(result)
    with pytest.raises(ValueError):
        RESULTS[name].model_validate({**result, "includes_sample": False})


def test_the_new_fields_are_published(http):
    out = {name: t.get("outputSchema") for name, t in registered_tools(http).items()}
    for name in ("get_progress", "get_trends"):
        assert "note" in out[name]["properties"] and "note" not in out[name]["required"], name
    for name in ("get_log", "get_goals"):
        assert "note" not in out[name]["properties"], name
    # Decision 3: no function's input or output schema, nor its description, says a word of sample data.
    for tool in registered_tools(http).values():
        assert "sample" not in json.dumps(tool).casefold(), tool["name"]
    assert "sample" not in json.dumps(guide.ANSWERS).casefold()  # the five's words, which guide gives since L6
    for name in ("set_goal", "get_goals", "get_progress"):  # and the goal's revision (docs/rebirth.md, Stage 8)
        assert GOAL_NUMBER_KEYS | KIND_KEYS | {"revision"} == set(out[name]["$defs"]["RevisedGoalNumbers"]["properties"]), name


# ---------------------------------------------------------------- stage 6 step 3: the plan line's five fields

def planned(n: dict, should: float, ahead: float | None, days: int | None, vs: str | None, line: str | None) -> dict:
    """A goal's numbers with the plan line's five fields. Invented figures, in the shapes of section E1."""
    return {**n, "should_be_today": should, "ahead_by": ahead, "days_ahead": days, "vs_plan": vs, "plan_line": line}


PLANNED = [
    planned(EVERY_KIND[0], 105.2, 2.7, 9, "ahead", "107.9 kg now against 105.2 kg on the plan line today: 2.7 kg ahead."),
    planned(EVERY_KIND[1], 80.3, 0.0, 0, "on the line", "On the plan line today, at 80.3 kg."),
    planned(EVERY_KIND[2], 80.1, -0.06, -2, "behind",  # rule 2: one more decimal in the sentence and in ahead_by
            "80.14 cm now against 80.08 cm on the plan line today: 0.06 cm behind."),
    planned(EVERY_KIND[3], 28.5, None, None, None, None),  # nothing to compare: only the line today
    planned({**EVERY_KIND[0], "goal_id": 5}, 120.0, -3.1, None, "behind",  # the target date has passed
            "116.9 kg now against the target of 120 kg: 3.1 kg behind."),
    planned({**EVERY_KIND[1], "goal_id": 6}, 78.0, 0.0, None, "on the line",  # ended, and at the target
            "78 kg now, at the target."),
    planned({**EVERY_KIND[1], "goal_id": 7}, 75.0, 0.1, 0, "ahead",  # off the line, under half a day's change
            "74.9 kg now against 75 kg on the plan line today: 0.1 kg ahead."),
]
LIFT_DETAIL = {
    "exercise": "Back Squat", "sessions": 3, "last_trained": "2026-11-10",
    "estimated_max_over_time": [{"date": "2026-11-10", "estimated_max_kg": 107.9}],
    "current_estimated_max_kg": 107.9,
    "best_set": {"weight_kg": 95.0, "reps": 4, "date": "2026-11-10", "estimated_max_kg": 107.9},
    "bests": [], "trend": None, "goal": PLANNED[0], "goals": [PLANNED[0], PLANNED[4]],
}
PLANNED_RESULTS = [
    *[("set_goal", set_goal_result(n)) for n in PLANNED],
    ("get_goals", {**GOALS_FULL, "goals": PLANNED}),
    ("get_progress", {"today": "2026-11-10", "lifts": [], "goals": PLANNED,
                      "how": "How.", "links": {"progress": f"{SITE}/progress"}}),
    ("get_progress", {"today": "2026-11-10", "lift": LIFT_DETAIL, "how": "How.",
                      "links": {"progress_lift": f"{SITE}/progress/Back%20Squat"}}),
]
PLANNED_IDS = [*[f"set_goal {n['goal_id']} {n['kind']} {n['vs_plan']}" for n in PLANNED], "get_goals",
               "get_progress goals",
               "get_progress lift"]


@pytest.mark.parametrize("name, result", PLANNED_RESULTS, ids=PLANNED_IDS)
def test_the_plan_line_fields_are_modelled_at_every_depth_nulls_and_all(name, result):
    model = RESULTS[name]
    assert unmodelled(told(result), model, name) == set()
    parsed = model.model_validate(told(result)).model_dump(by_alias=True)
    goals = {"set_goal": lambda r: [r["progress"]], "get_goals": lambda r: r["goals"],
             "get_progress": lambda r: r.get("goals") or [r["lift"]["goal"], *r["lift"]["goals"]]}[name]
    sent, kept = goals(result), goals(parsed)
    assert sent and [{k: g[k] for k in PLAN_LINE_KEYS} for g in kept] == [
        {k: g[k] for k in PLAN_LINE_KEYS} for g in sent]  # every depth keeps the five as sent, nulls included


def test_goal_numbers_without_the_plan_line_still_validate_and_a_wrong_type_does_not():
    from app.mcp_schemas import RevisedGoalNumbers

    for n in EVERY_KIND:  # no plan-line keys at all
        parsed = RevisedGoalNumbers.model_validate(n)
        assert all(getattr(parsed, k) is None for k in PLAN_LINE_KEYS), n["kind"]
    for key, wrong in (("should_be_today", "80 kg"), ("ahead_by", "ahead"), ("days_ahead", 2.5), ("vs_plan", 1),
                       ("plan_line", ["a", "b"])):
        with pytest.raises(ValueError):
            RevisedGoalNumbers.model_validate({**PLANNED[0], key: wrong})


def test_the_plan_line_fields_are_published_optional_and_described(http):
    out = {name: t.get("outputSchema") for name, t in registered_tools(http).items()}
    for name in ("set_goal", "get_goals", "get_progress"):
        goal = out[name]["$defs"]["RevisedGoalNumbers"]
        assert PLAN_LINE_KEYS <= set(goal["properties"]), name
        assert not PLAN_LINE_KEYS & set(goal.get("required", [])), name
        for key in PLAN_LINE_KEYS:
            assert goal["properties"][key]["description"], (name, key)
    words = out["get_goals"]["$defs"]["RevisedGoalNumbers"]["properties"]
    assert all(w in words["vs_plan"]["description"] for w in ("ahead", "on the line", "behind"))
    assert "say as written" in words["plan_line"]["description"]
    assert "one more decimal" in words["plan_line"]["description"]
    assert "0 on the line" in words["ahead_by"]["description"]
    assert "0 on the line while the line runs" in words["days_ahead"]["description"]
    # The reviewed cases (stage 6 step 3 fix round): each one a sentence that was missing or false before.
    assert "the target when target_date is on or before start_date" in words["should_be_today"]["description"]
    assert "Once the target date has passed, or when the line has no length, it is measured against the target" \
        in words["ahead_by"]["description"]
    assert "0 also comes with ahead or behind, when the gap is under half a day's change" \
        in words["days_ahead"]["description"]
    assert "for a cardio_best time under half a second" in words["vs_plan"]["description"]
    assert "or against the target once the target date has passed or when the line has no length" \
        in words["vs_plan"]["description"]
    assert "Once the target date has passed, or when the line has no length, it compares latest with the target" \
        in words["plan_line"]["description"]
    assert "'78 kg now, at the target.'" in words["plan_line"]["description"]


def test_can_and_cant_names_the_plan_line_its_fields_and_the_rounded_cardio_weight():
    text = " ".join(CAN_AND_CANT.read_text(encoding="utf-8").split())
    for words in ("a straight line from the goal's start to its target",
                  "The plan line and the status answer different questions",
                  "The status asks if the target can still be reached by its date",
                  "`estimate_weight_kg` is rounded with `estimate.weight_kg`",
                  "A goal's `should_be_today` and `ahead_by` round at the goal unit's step: 1 decimal for kg and cm, "
                  "whole bpm, minutes to 2 decimals.",
                  "`ahead_by` takes one more decimal when latest and `should_be_today` would otherwise read the "
                  "same, never for a cardio time.",
                  *(f"`{key}`" for key in sorted(PLAN_LINE_KEYS))):
        assert words in text, words


def as_stored(result: dict) -> dict:
    """An invented answer of the contract's shape as the plan store gives it: each goal with its revision, which the
    result models of the site ask for (docs/rebirth.md, What a switched entry has)."""
    def revised(goal):
        return goal if goal is None else {**goal, "revision": 3}

    out = dict(result)
    for key in ("goal", "progress"):
        if key in out:
            out[key] = revised(out[key])
    if "goals" in out:
        out["goals"] = [revised(g) for g in out["goals"]]
    if "closed" in out:
        out["closed"] = [revised(g) for g in out["closed"]]
    if "lift" in out:
        out["lift"] = as_stored(out["lift"])
    return out


@pytest.mark.parametrize("name, result, show", [
    (*case, show) for case, show in zip(PLANNED_RESULTS[-3:], ("goals", "progress", "lift:back-squat"))],
    ids=PLANNED_IDS[-3:])
def test_a_goal_read_with_the_plan_line_answers_through_the_wrapper(http, monkeypatch, name, result, show):
    result = as_stored(result)
    monkeypatch.setattr(*READ_BY.get(name, (services, name)), lambda *args, **kwargs: result)
    arguments = {"exercise": "Back Squat"} if "lift" in result else None
    # the wrapper's check and the library's both pass it, and its links give way to the page that draws it (Stage 10)
    assert ok(http, sign(), name, arguments) == {**result, "links": drawn(show)}


@pytest.mark.parametrize("name, result", [s for s in NEW_SHAPES if s[0] != "set_goal"],
                         ids=[i for i in NEW_SHAPE_IDS if not i.startswith("set_goal")])
def test_a_new_read_answers_through_the_wrapper_nulls_and_all(http, monkeypatch, name, result):
    result = as_stored(result)
    received = []

    def fake(*args, **kwargs):
        received.append((args, kwargs))
        return result

    monkeypatch.setattr(*READ_BY.get(name, (services, name)), fake, raising=False)
    token = sign()
    # the wrapper's check and the library's both pass it, and its links give way to the page that draws it (Stage 10)
    assert ok(http, token, name) == {**result, "links": drawn(name.removeprefix("get_"))}
    assert received == [((one_user().id,), {})]


@pytest.mark.parametrize("goal", EVERY_KIND, ids=[n["kind"] for n in EVERY_KIND])
def test_set_goal_of_every_kind_answers_through_the_wrapper(http, monkeypatch, goal):
    received = []
    answer = as_stored(set_goal_result(goal))
    monkeypatch.setattr(services, "set_goal", lambda account, data, by: received.append(data) or answer)
    arguments = {"kind": goal["kind"], "target_value": goal["target_value"], "target_date": goal["target_date"],
                 **{k: goal[k] for k in ("exercise", "measurement_kind", "distance_km") if goal[k] is not None}}
    # the one answer shape: the entry's revision beside its id, and a summary (docs/rebirth.md, Stage 8)
    assert ok(http, sign(), "set_goal", arguments) == {**told(answer), "revision": 3, "summary": "Goal saved."}
    assert received == [arguments]  # every argument sent, and nothing left out sent as null


@pytest.mark.parametrize("level", ["log", "log_delete"])
def test_the_new_reads_run_at_both_settings(http, monkeypatch, level):  # switch decision 1: was at read only
    token = sign()
    whoami(http, token)
    set_switch(one_user().id, level)
    received = spy_on_services(monkeypatch)
    for name in ("get_trends", "get_goals"):
        assert failed(http, token, name)["error"] == "spy" and name in received, name


# ---------------------------------------------------------------- stage 5: the sentences Claude reads

# The instructions carry the month-end rule's short form; set_goal's description and its target_date keep MONTH_END_RULE
# word for word. log's kind words name sleep, steps, resting heart rate and water.
GOALS_SENTENCE = ("Goals: a goal by the end of a month takes that month's last day as target_date, the next such day "
                  "after today.")
# first-time-set-up.md, the note of 2026-12-27: one function for how it is going, in one sentence of the opening text. With
# the question itself since one-read.md, B.
# OVERALL_RULE and GOALS_RULE stay in the descriptions of get_trends and get_goals.
GOING_SENTENCE = "For advice, a plan, a why, or how they are doing, use get_figures once, with question."
OPENING_SENTENCE = "Spotter is the person's own record of lifts, body weight, measurements, food, cardio and goals."
ROUTING_SENTENCE = "Record entries with write_log: what one message holds goes in one call, as items."


def test_every_stage_5_sentence_is_in_the_instructions():
    text = agent_text.INSTRUCTIONS
    for rule in (GOING_SENTENCE, agent_text.SETTINGS_RULE, mcp_server.FOOD_NAME_RULE):
        assert rule in text, rule
    assert mcp_server.GOALS_MONTH_END == GOALS_SENTENCE
    assert " " + GOALS_SENTENCE + " Food: " in text  # where the long rule sat
    assert mcp_server.MONTH_END_RULE not in text and text.count("Goals: ") == 1


def test_the_instructions_send_every_entry_to_log_after_the_sentence_on_lift_names_and_name_none_of_the_five():
    text = agent_text.INSTRUCTIONS
    lift = "Name a lift or activity in the person's own words, such as squat or walk: Spotter picks it."
    # Since 2026-12-27 it stands second, before the sentence on lift names: some apps show the first 512 characters alone.
    assert text.startswith(OPENING_SENTENCE + " " + ROUTING_SENTENCE + " ") and lift in text
    assert not [name for name in LOG_FUNCTIONS if name in text]
    assert len(text) < 4096 and text.endswith(PLAN_LINE_SENTENCE)
    assert text.count("Goals: ") == 1 and mcp_server.GOALS_MONTH_END in text and mcp_server.MONTH_END_RULE not in text
    for word in ("sleep", "steps", "resting heart rate", "water"):  # what the sleep sentence named, now in log's kind
        assert word in log_shape.LOG_KIND_DESCRIPTION, word
    from . import text_rules as tr
    assert tr.check(ROUTING_SENTENCE, tr.CLAUDE) == []


def test_no_entry_a_new_chat_lists_names_one_of_the_five(http):
    # log-and-guide.md L2, rows 2 to 4 and 6 to 8: a new chat lists log and guide, so its text names log, never the five.
    named = {t["name"]: [f for f in LOG_FUNCTIONS if f in json.dumps(t)]
             for t in [*registered_tools(http).values(), *tool_list(http, sign())]}
    assert {name: five for name, five in named.items() if five} == {}


# 2026-11-20: the meal rule leads with sending the meal the person named, in the instructions, in log_food's meal
# field and in can-and-cant. With none named, the meal is still left out and the clock picks it.
MEAL_SENTENCE = "Send the meal the person named for a food; with none named, leave it out. Never ask which meal."
MEAL_FIELD = ('breakfast, lunch, dinner or snack. Send the meal the person named for this food, such as lunch for '
              '"had a salad at lunch". With none named, leave it out: Spotter picks it from their clock.')
MEAL_DOC = ("**The meal.** The assistant passes the meal the person named for a food, and never asks. Otherwise Spotter "
            "picks it from the person's own clock: 04:00 to 11:00 breakfast, 11:00 to 16:00 lunch, 16:00 to 22:00 "
            "dinner, otherwise snack (22:00 to 04:00, so half past midnight is a snack, not breakfast).")


def test_the_meal_rule_leads_with_sending_the_meal_the_person_named(http):
    from . import text_rules as tr
    text = agent_text.INSTRUCTIONS
    assert mcp_server.FOOD_NAME_RULE + " " + MEAL_SENTENCE + " Cardio: " in text
    assert "Leave the meal out unless" not in text and text.count("which meal") == 1
    # log_food is no longer registered (L6): its words as mcp_schemas holds them, which guide food gives.
    schema = mcp_schemas.LOG_ARGUMENTS["log_food"].model_json_schema()
    assert schema["$defs"]["FoodEntryIn"]["properties"]["meal"]["description"] == MEAL_FIELD
    assert "only when the person named" not in json.dumps([schema, mcp_schemas.LOG_FOOD_DESCRIPTION])
    doc = " ".join(CAN_AND_CANT.read_text(encoding="utf-8").split())
    assert MEAL_DOC in doc and "passes a meal only when" not in doc
    for words in (MEAL_SENTENCE, MEAL_FIELD):
        assert tr.check(words, tr.CLAUDE) == [], words


# ---------------------------------------------------------------- stage 6: how Claude replies (T8)

# The contract's paragraph, word for word (stage-6.md, section D). Step 3 adds its plan_line sentence.
REPLY_PARAGRAPH = (
    "How to reply: plain words, one fact a line. Quote each number as Spotter gives it, with its unit: never add "
    "decimals, never round further, and never recalculate one yourself. Where a summary gives a figure, say the "
    "summary's figure. Say \"about\" as a word, never as a symbol. No dashes between clauses: use a colon, a comma "
    "or a full stop. Name an estimate as an estimate. Where a goal carries plan_line, say it as written, and do "
    "not also quote latest, should_be_today or ahead_by."
)
# In the rule 2 case plan_line carries one more decimal than latest: a reply must not give two figures for now.
PLAN_LINE_SENTENCE = ("Where a goal carries plan_line, say it as written, and do not also quote latest, "
                      "should_be_today or ahead_by.")
# The estimate sentence, with the one exception the food rule makes (stage 6 step 3).
ESTIMATE_SENTENCE = "Quote Spotter's numbers; never estimate your own, except what a food or a pill holds, marked as an estimate."


def test_the_instructions_carry_the_reply_paragraph():
    assert mcp_server.REPLY_RULE == REPLY_PARAGRAPH
    assert REPLY_PARAGRAPH in agent_text.INSTRUCTIONS


def test_the_plan_line_sentence_ends_the_reply_paragraph_and_names_a_modelled_field():
    # Step 2 held plan_line out of the instructions; step 3 models it, so the paragraph ends with it.
    assert mcp_server.REPLY_RULE.endswith(" " + PLAN_LINE_SENTENCE)
    assert agent_text.INSTRUCTIONS.endswith(" " + PLAN_LINE_SENTENCE)  # the last sentence of the instructions
    assert agent_text.INSTRUCTIONS.count("plan_line") == 1
    from app.mcp_schemas import GoalNumbers

    assert "plan_line" in GoalNumbers.model_fields  # the instructions never name a field no result carries


def test_the_estimate_sentence_leaves_room_for_the_food_rule():
    text = agent_text.INSTRUCTIONS
    assert ESTIMATE_SENTENCE in text
    assert "never estimate your own. " not in text  # the old sentence, with no exception, is gone
    assert "you may estimate, and must say so" in mcp_server.FOOD_RULE and mcp_server.FOOD_RULE in text


def test_the_descriptions_carry_the_same_sentences(http):
    tools = registered_tools(http)
    assert agent_text.OVERALL_RULE in tools["get_trends"]["description"]  # the site's own words (Stage 8 and 10)
    assert mcp_server.GOALS_RULE in tools["get_goals"]["description"]
    for name in ("get_trends", "get_goals"):
        assert "Quote these numbers" in tools[name]["description"], name
    goal = tools["set_goal"]
    assert mcp_server.MONTH_END_RULE in goal["description"]
    assert mcp_server.MONTH_END_RULE in goal["inputSchema"]["properties"]["target_date"]["description"]
    for kind in ("lift", "bodyweight", "measurement", "cardio_best"):
        assert kind in goal["inputSchema"]["properties"]["kind"]["description"], kind
    target = goal["inputSchema"]["properties"]["target_value"]["description"]
    for words in ("A lift: an estimated one-rep max in weight_unit", "Body weight: in weight_unit",
                  "A measurement: its own unit", "A cardio_best: minutes"):  # units.md R12
        assert words in target, words
    for kind in ("waist", "hips", "chest", "arm", "thigh", "resting_hr"):
        assert kind in goal["inputSchema"]["properties"]["measurement_kind"]["description"], kind
    assert "cardio_best" in goal["inputSchema"]["properties"]["distance_km"]["description"]
    # log_food is no longer registered (L6): its words as mcp_schemas holds them, which guide food gives.
    entry = mcp_schemas.LOG_ARGUMENTS["log_food"].model_json_schema()["$defs"]["FoodEntryIn"]
    assert mcp_server.FOOD_NAME_RULE in mcp_schemas.LOG_FOOD_DESCRIPTION
    assert mcp_server.FOOD_NAME_RULE in entry["properties"]["description"]["description"]
    assert "description" not in entry.get("required", [])  # optional: a saved or USDA food defaults to its name


def test_can_and_cant_states_the_goal_kinds_the_trends_and_the_settings_clicks():
    text = " ".join(CAN_AND_CANT.read_text(encoding="utf-8").split())
    for words in ("`lift`", "`bodyweight`", "`measurement`", "`cardio_best`",
                  "The best session in the last 28 days, else the latest session's",
                  "| kg | The latest weigh-in |", "The latest value of that kind",
                  "The best time for the distance in the last 28 days, else the latest",
                  "Steps, sleep hours and water are a day's amount", "the last day of that month",
                  "Nothing in it is smoothed", "a straight line through the weigh-ins of the last 6 weeks",
                  "It needs 4 days with a weigh-in",
                  "food logged on at least 14 of the last 21 days", "7,700 kcal a kg",
                  "it never sets the calorie target", "When a goal may be reached",
                  "a day further off than twice the history",
                  "the person's own clicks on Settings", "No function does either", "The assistant never offers to do them",
                  "finds no account", "no account is made from it",
                  "`too_many_reads`", "`get_trends`", "`get_goals`"):
        assert words in text, words
    lines = CAN_AND_CANT.read_text(encoding="utf-8").splitlines()
    rows = [m.group(1) for line in lines if (m := re.match(r"\| `([a-z_]+)` \| ", line))]
    # The function table: one row each, in order, and none for an older name; then the claude_can table's setting log.
    assert [r for r in rows if r in {*FUNCTIONS, *LISTED}] == [*LISTED, "log"]
    # switch decision 1: two settings, the default first, and no row for read
    settings = lines[lines.index("`whoami` reports `claude_can`, the person's setting for what the assistant may do:"):]
    assert [line for line in settings if re.match(r"\| `(read|log|log_delete)`", line)] == [
        "| `log_delete` (the default) | Everything, `delete_entry` too. |", "| `log` | Everything except `delete_entry`. |"]


def test_can_and_cant_lists_every_function_once_in_order_and_counts_none(http):
    """The first table under "What the assistant may do" has one row a function, in the published order, and the sentence
    above it holds no number (tidy.md item 4). It stops at that table: the claude_can table after it has rows of the
    same shape."""
    lines = CAN_AND_CANT.read_text(encoding="utf-8").splitlines()
    section = lines[lines.index("## What the assistant may do") + 1:]
    start = next(i for i, line in enumerate(section) if line.startswith("|"))
    table = list(itertools.takewhile(lambda line: line.startswith("|"), section[start:]))
    rows = [re.match(r"\| `([a-z_]+)` \| ", line).group(1) for line in table[2:]]
    offered = [t["name"] for t in tool_list(http, sign())]
    assert rows == LISTED and set(rows) == set(offered) and len(rows) == len(offered)
    sentence = " ".join(line for line in section[:start] if line.strip())
    assert sentence == ("The assistant may call these functions, and nothing else. In the list it reads at the start, `write_log`, "
                        "`read_log`, `get_figures` and `guide` stand in full, and each of the others is a line, with its "
                        "page in `guide`:"), sentence
    assert not re.search(rf"\b{NUMBER}\b", sentence, re.IGNORECASE), sentence


# ---------------------------------------------------------------- stage 5: find_food's read limit

def test_too_many_reads_reaches_claude_as_an_error_with_the_wait(http, monkeypatch):
    refusal = {"error": "too_many_reads", "message": "120 lookups in the last 10 minutes.",
               "fix": "Wait 3 minutes, then retry.", "wait_minutes": 3}
    monkeypatch.setattr(services, "find_food", lambda *a, **k: refusal)
    result = call(http, sign(), "find_food", {"query": "dal"})
    assert result["isError"] is True and result["structuredContent"] == refusal
    assert result["content"][0]["text"] == compact(refusal)
    with db.session_scope() as session:
        row = session.scalars(select(CallLog)).one()
        assert (row.function, row.ok, row.error_code) == ("find_food", False, "too_many_reads")


def test_the_real_read_limit_reaches_claude(http):
    token = sign()
    whoami(http, token)
    account = account_id_of(token)
    now = db.utcnow()
    with db.session_scope() as session:
        session.add_all(CallLog(function="find_food", started_at=now, ms=1, ok=True, error_code=None,
                                result_bytes=10, user_id=account) for _ in range(125))
    error = failed(http, token, "find_food", {"query": "dal"})
    assert error["error"] == "too_many_reads" and error["fix"]


# ---------------------------------------------------------------- stage 5: with the real services

def test_set_goal_of_every_kind_through_mcp(http):
    token = sign()
    today = date.fromisoformat(whoami(http, token)["today"])
    by = (today + timedelta(days=90)).isoformat()
    ok(http, token, "log", {"kind": "lifts", "parts": squat_parts(90)})
    ok(http, token, "log", {"kind": "bodyweight", "details": {"kg": 80}})
    ok(http, token, "log", {"kind": "measurement", "details": {"kind": "waist", "value": 88}})
    ok(http, token, "log", {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 30, "distance_km": 5}]})
    cases = [({"kind": "lift", "exercise": "Back Squat", "target_value": 120}, "kg", "up"),  # now: 105, Epley
             ({"kind": "bodyweight", "target_value": 75}, "kg", "down"),
             ({"kind": "measurement", "measurement_kind": "waist", "target_value": 80}, "cm", "down"),
             ({"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5, "target_value": 28}, "min", "down")]
    ids = []
    for arguments, unit, direction in cases:
        result = ok(http, token, "set_goal", {**arguments, "target_date": by})
        progress = result["progress"]
        # the five plan-line keys included, and its revision (docs/rebirth.md, What a switched entry has)
        assert set(progress) == GOAL_NUMBER_KEYS | {"revision"}, arguments["kind"]
        assert (progress["kind"], progress["unit"], progress["direction"]) == (arguments["kind"], unit, direction)
        assert progress["measurement_kind"] == arguments.get("measurement_kind")
        assert progress["distance_km"] == arguments.get("distance_km")
        assert result["goal"]["unit"] == unit and progress["start_value"] is not None
        ids.append(result["id"])
    goals = ok(http, token, "get_goals")["goals"]
    assert [g["goal_id"] for g in goals] == ids
    assert [g["label"] for g in goals][2:] == ["Waist 80 cm", "Outdoor Run 5 km in 28:00"]


def test_set_goal_refusals_carry_fixes_that_work(http):
    token = sign()
    today = date.fromisoformat(whoami(http, token)["today"])
    by = (today + timedelta(days=90)).isoformat()
    steps = ok(http, token, "set_goal", {"kind": "measurement", "measurement_kind": "steps", "target_value": 10000,
                                         "target_date": by})  # one-way-in.md: a day's amount, kept as one, with no day it ends
    assert (steps["shape"], steps["amount"]["of"], steps["amount"]["value"], steps.get("goal")) == ("amount", "steps", 10000, None)
    bare = ok(http, token, "set_goal", {"kind": "measurement", "measurement_kind": "waist", "target_value": 80,
                                        "target_date": by})
    assert bare["shape"] == "reach" and bare["goal"]["start_value"] is None  # nothing logged yet: it starts from the first entry
    no_number = failed(http, token, "set_goal", {"kind": "measurement", "measurement_kind": "waist", "target_date": by})
    assert "target_value" in no_number["fix"]
    no_distance = failed(http, token, "set_goal", {"kind": "cardio_best", "exercise": "Outdoor Run", "target_value": 28,
                                                   "target_date": by, "start_value": 31})
    assert "distance_km" in no_distance["fix"]
    ok(http, token, "set_goal", {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5,
                                 "target_value": 28, "target_date": by, "start_value": 31})


def test_the_new_reads_are_the_services_own_dicts(http):
    token = sign()
    ok(http, token, "log", {"kind": "bodyweight", "details": {"kg": 80}})
    ok(http, token, "set_goal", {"kind": "bodyweight", "target_value": 75, "target_date": a_year_on(http, token)})
    account = one_user().id
    # but for their links, which give way to the page that draws each (docs/rebirth.md, Stage 10, the page a link opens)
    assert ok(http, token, "get_trends") == {**mcp_server.review.get_trends(account), "links": drawn("trends")}
    assert ok(http, token, "get_goals") == {**services.get_goals(account), "links": drawn("goals")}
    assert ok(http, token, "get_goals", {"include_closed": True}) == {
        **services.get_goals(account, include_closed=True), "links": drawn("goals&closed=1")}

# ================================================================ import_entries through MCP (import pass B)

def import_person(http) -> tuple[str, date]:
    """A person with a time zone, as an import needs one. Returns their token and their today."""
    token = sign()
    ok(http, token, "update_settings", {"time_zone": "Asia/Kolkata"})
    return token, date.fromisoformat(ok(http, token, "whoami")["today"])


def entry_rows() -> int:
    """Every entry row of every person, deleted ones too."""
    with db.session_scope() as session:
        return sum(session.scalar(select(func.count()).select_from(m)) for m in services.entry_kinds().values())


def every_table() -> dict:
    """Every row of every table but the call log (each call adds its own row), to compare before and after."""
    from app.models import Base

    with db.session_scope() as session:
        return {t.name: sorted(tuple(str(v) for v in row) for row in session.execute(select(t)).all())
                for t in Base.metadata.sorted_tables if t.name != CallLog.__tablename__}


def import_calls() -> int:
    with db.session_scope() as session:
        return session.scalar(select(func.count()).select_from(CallLog).where(CallLog.function == "import_entries"))


def logged_by_values(value: Any) -> list[str]:
    """Every logged_by in a result, at any depth."""
    if isinstance(value, list):
        return [v for item in value for v in logged_by_values(item)]
    if not isinstance(value, dict):
        return []
    own = [value["logged_by"]] if "logged_by" in value else []
    return own + [v for k, item in value.items() if k != "logged_by" for v in logged_by_values(item)]


def test_import_entries_publishes_named_fields_and_a_strict_dry_run_with_no_default(http):
    from app.services import imports

    tool = registered_tools(http)["import_entries"]
    schema = tool["inputSchema"]
    # docs/rebirth.md, Stage 9: the token a preview gives and the app the rows came from (P1), own names (PX-B).
    assert list(schema["properties"]) == ["rows", "dry_run", "weight_unit", "distance_unit", "length_unit", "key",
                                          "token", "source", "own"]
    # key is the wrapper's, never the service's (idempotency.md decision 10): the service still takes its five.
    assert set(schema["properties"]) - {"key", "token", "source", "own"} == set(imports.CALL_FIELDS)
    assert schema["required"] == ["rows"]
    dry = schema["properties"]["dry_run"]
    assert dry["type"] == "boolean" and "default" not in dry and "anyOf" not in dry  # left out is the preview
    rows = schema["properties"]["rows"]
    assert (rows["minItems"], rows["maxItems"]) == (1, 200) and rows["items"] == {"$ref": "#/$defs/BoundImportRow"}
    # Named fields for every kind: each row, set and food entry is an object, never a positional list.
    row, one_set, one_food = (schema["$defs"][n] for n in ("BoundImportRow", "BoundSetIn", "BoundFoodIn"))
    assert list(row["properties"]) == ["kind", "date", "sets", "notes", "weight", "measurement_kind", "value",
                                       "entries", "exercise", "minutes", "distance", "incline_pct", "speed", "avg_hr",
                                       "machine_kcal", "source"]
    assert row["required"] == ["kind", "date"]
    assert set(row["properties"]) - {"kind", "date", "source"} == {f for fields in imports.ROW_FIELDS.values() for f in fields}
    # Stage 9, fix job F: a set of reps, a time or a distance; a food's macros and portion; Stage 10: its notes.
    assert set(one_set["properties"]) == {*imports.SET_FIELDS, "time_s", "distance"}
    assert set(one_set["required"]) == {"exercise", "weight"}
    assert set(one_food["properties"]) == {*imports.FOOD_FIELDS, "protein_g", "carbs_g", "fat_g", "portion", "notes"}
    assert set(one_food["required"]) == set(imports.FOOD_FIELDS)
    assert {"speed_kmh", "distance_km", "kg"}.isdisjoint(row["properties"])
    assert "distance_unit an hour" in row["properties"]["speed"]["description"]
    # No unit has a default (fix round on 7e95ee9): each says a call without it is refused, none "leave out for kg".
    for unit in ("weight_unit", "distance_unit", "length_unit"):
        spec = schema["properties"][unit]
        assert "a call without it is refused" in spec["description"] and "Leave out" not in spec["description"], unit
        assert spec["default"] is None  # left out is not sent: the service refuses a quantity without it
    description = tool["description"]
    assert "never assumes a unit" in description
    assert "a call without one its rows need is refused, a preview too" in description


def test_import_entries_is_annotated_as_the_log_functions_are(http):
    """Ruled after fix round 3: a write, not a setting. It writes up to 200 rows with no undo, a re-run can write again
    in the documented cases, and every real call counts against the write limit."""
    tools = registered_tools(http)
    hints = {name: {k: v for k, v in t["annotations"].items() if k != "title"} for name, t in tools.items()}
    assert hints["import_entries"] == WRITE_HINTS == hints["log"]  # the five, no longer registered (L6), are not here
    for name in ("import_entries", "log"):
        assert tools[name]["annotations"]["title"] == tools[name]["title"], name
    assert hints["import_entries"]["idempotentHint"] is False


def test_who_logged_it_names_import_wherever_a_result_says(http):
    outputs = {name: t["outputSchema"] for name, t in registered_tools(http).items() if "outputSchema" in t}
    said = {(name, owner): spec["description"] for name, out in outputs.items()
            for owner, obj in [("", out), *out.get("$defs", {}).items()]
            for prop, spec in obj.get("properties", {}).items() if prop == "logged_by"}
    # Session was published only in log_lifts' output schema; log publishes none (log-and-guide.md N6), so since L6
    # no published schema holds it.
    # Each now with its notes and its events (docs/rebirth.md, What a switched entry has, and Stage 10, notes).
    assert {owner for _, owner in said} == {"WithNotesReading", "WithNotesMeasureEvent", "WithNotesMeasureLine",
                                            "ActivityLogSession"}
    assert set(said.values()) == {"Who logged it: claude, web or import."}


@pytest.mark.parametrize("value", ["false", "no", 0, 1, "true", "off", ""],
                         ids=["'false'", "'no'", "0", "1", "'true'", "'off'", "blank"])
def test_a_dry_run_that_is_not_a_bool_is_refused_before_the_service_and_writes_nothing(http, value):
    """pydantic's default reads "no", "off" and 0 as false. Strict, the schema refuses each, so a loose value
    never reaches the service as a bool: nothing written. inputs.md D11 and D12: the refusal is Spotter's own, and
    its call writes one row (was: the library's text, and no row)."""
    token, today = import_person(http)
    row = {"kind": "bodyweight", "date": (today - timedelta(days=3)).isoformat(), "weight": 80}
    result = call(http, token, "import_entries", {"rows": [row], "dry_run": value})
    assert result["isError"] is True
    refused = result["structuredContent"]
    assert refused["error"] == "invalid_field" and refused["message"].startswith("dry_run must be true or false, not ")
    assert refused["fix"] == "Send dry_run as true or false, or leave it out."
    assert import_calls() == 1  # the refusal ran through the wrapper: one row, refused at the check
    assert entry_rows() == 0


def test_a_dry_run_of_null_is_one_left_out_the_preview(http):
    """A client that sends every field, null where nothing was said, sends nothing by it (app/reading.py, without_nulls):
    the call is the preview, and nothing is written. Before the move it was refused beside the values above."""
    token, today = import_person(http)
    row = {"kind": "bodyweight", "date": (today - timedelta(days=3)).isoformat(), "weight": 80}
    shown = ok(http, token, "import_entries", {"rows": [row], "weight_unit": "kg", "dry_run": None})
    assert shown["dry_run"] is True and shown["summary"].startswith("Preview, nothing written.")
    assert entry_rows() == 0


SHOWN_ROWS = {"import_batch", "import_item", "weight_proposal"}


def test_dry_run_true_false_or_left_out(http):
    token, today = import_person(http)
    row = {"kind": "bodyweight", "date": (today - timedelta(days=3)).isoformat(), "weight": 80}
    for arguments in ({"rows": [row]}, {"rows": [row], "dry_run": True}):
        before = every_table()
        preview = ok(http, token, "import_entries", {**arguments, "weight_unit": "kg"})
        assert preview["dry_run"] is True and preview["summary"].startswith("Preview, nothing written.")
        # was entry_rows() == 0: now every table, row by row, but the call log, and what holds the rows shown for the
        # yes to them (docs/rebirth.md, Stage 9, package P1: the preview's staged batch, under its token)
        assert {t: rows for t, rows in every_table().items() if t not in SHOWN_ROWS} == {
            t: rows for t, rows in before.items() if t not in SHOWN_ROWS}
    unseen = failed(http, token, "import_entries", {"rows": [row], "dry_run": False, "weight_unit": "kg"})
    assert unseen["error"] == "missing_field" and entry_rows() == 0  # a write is of rows shown: the token says which
    written = ok(http, token, "import_entries", {"rows": [row], "dry_run": False, "weight_unit": "kg",
                                                 "token": preview["token"]})
    assert written["dry_run"] is False and written["row_outcomes"]["written"] == 1 and entry_rows() == 1
    assert import_calls() == 4  # one call-log row a call, a preview too: each is one write of the limit


def test_the_wrapper_passes_the_fields_sent_and_a_row_as_sent(http, monkeypatch):
    token = sign()
    whoami(http, token)
    account = one_user().id
    received = spy_on_services(monkeypatch)
    row = {"kind": "cardio_entry", "date": "2026-01-04", "exercise": "Outdoor Run", "minutes": 30.0, "distance": 3.1}
    failed(http, token, "import_entries", {"rows": [row]})
    assert received["import_entries"] == ((account, {"rows": [row]}, "claude"), {})  # no dry_run, no unit added
    failed(http, token, "import_entries", {"rows": [row], "dry_run": True, "weight_unit": "LB"})
    assert received["import_entries"] == ((account, {"rows": [row], "dry_run": True, "weight_unit": "LB"}, "claude"),
                                          {})


def test_a_field_a_row_does_not_take_reaches_the_service_and_fails_its_row(http):
    """A row, set or food entry field the schema does not name is passed on, not dropped: the service refuses its
    row in its own words. Dropped, a misspelt speed_kmh or distance_km would go in as a row without it."""
    token, today = import_person(http)
    on = (today - timedelta(days=3)).isoformat()
    r = ok(http, token, "import_entries", {"rows": [
        {"kind": "cardio_entry", "date": on, "exercise": "Outdoor Run", "minutes": 30, "speed_kmh": 10},
        {"kind": "cardio_entry", "date": on, "exercise": "Outdoor Run", "minutes": 30, "distance_km": 5},
        {"kind": "bodyweight", "date": on, "weight": 80, "kg": 80},
        {"kind": "lift_session", "date": on, "sets": [{"exercise": "Deadlift", "weight": 100, "reps": 5,
                                                       "weight_kg": 100}]},
        {"kind": "food_entry", "date": on, "entries": [{"description": "Oats", "kcal": 350, "meal": "breakfast",
                                                         "estimated": True}]}], "weight_unit": "kg"})
    assert [f["message"] for f in r["failed"]] == [
        "Row 1: 'speed_kmh' is not a field of a cardio_entry row.",
        "Row 2: 'distance_km' is not a field of a cardio_entry row.",
        "Row 3: 'kg' is not a field of a bodyweight row.", "Row 4, set 1: 'weight_kg' is not a field of a set.",
        "Row 5, entry 1: 'estimated' is not a field of an imported food entry."]
    assert "speed" in r["failed"][0]["fix"].split(": ")[1].split(", ")
    assert r["row_outcomes"]["failed"] == 5 and entry_rows() == 0


@pytest.mark.parametrize("misspelt, unit, value, row", [
    ("weight_units", "weight_unit", "lb", {"kind": "bodyweight", "weight": 176}),
    ("distance_units", "distance_unit", "mi", {"kind": "cardio_entry", "exercise": "Outdoor Run", "minutes": 30,
                                               "distance": 3.1}),
    ("length_units", "length_unit", "in", {"kind": "measurement", "measurement_kind": "waist", "value": 33.5})])
@pytest.mark.parametrize("dry_run", [None, True, False], ids=["left out", "preview", "real"])
def test_a_misspelt_unit_argument_ends_in_the_missing_unit_refusal(http, misspelt, unit, value, row, dry_run):
    """Was: the MCP library dropped an argument the function does not name, and the dropped unit ended in the
    service's missing_unit refusal. inputs.md D1: an unknown key is refused by name, before the service, preview or
    not, and its fix names the unit's own field (D3, by spelling)."""
    token, today = import_person(http)
    sent = {"rows": [{**row, "date": (today - timedelta(days=3)).isoformat()}], misspelt: value,
            **({} if dry_run is None else {"dry_run": dry_run})}
    refused = failed(http, token, "import_entries", sent)
    assert refused["error"] == "invalid_field", refused
    assert refused["message"] == f"'{misspelt}' is not a field of import_entries."
    assert refused["fix"].endswith(f" The nearest field is {unit}.")
    assert entry_rows() == 0 and import_calls() == 1  # refused at the check: one call, one write of the limit


def test_a_row_of_the_wrong_type_is_refused_whole_by_the_schema_and_writes_nothing(http):
    """Ruled in the fix round on 7e95ee9: a call that does not fit the function's shape is refused whole, before the
    service. Nothing is written. A row the rules refuse fails alone
    (test_a_field_a_row_does_not_take_reaches_the_service_and_fails_its_row). inputs.md D11 and D12: the refusal is
    Spotter's own, naming the row and the set, and its call writes one row (was: the library's text, and no row)."""
    token, today = import_person(http)
    on = (today - timedelta(days=3)).isoformat()
    result = call(http, token, "import_entries", {"rows": [
        {"kind": "bodyweight", "date": on, "weight": 80},
        {"kind": "lift_session", "date": on, "sets": [{"exercise": "Deadlift", "weight": 100, "reps": 2.5}]}],
        "weight_unit": "kg", "dry_run": False})
    assert result["isError"] is True
    assert result["structuredContent"]["message"] == "Row 2, set 1: reps must be a whole number, not 2.5."
    assert import_calls() == 1 and entry_rows() == 0


def test_squat_barbell_is_read_as_back_squat(http):
    """The instructions promise no closest name. Strong's "Squat (Barbell)" got three barbell names as its closest
    until C4c's matcher, which reads it as Back Squat (contract exercise-list.md, "Matching order")."""
    token, today = import_person(http)
    r = ok(http, token, "import_entries", {"rows": [
        {"kind": "lift_session", "date": (today - timedelta(days=3)).isoformat(),
         "sets": [{"exercise": "Squat (Barbell)", "weight": 100, "reps": 5}]}], "weight_unit": "kg"})
    assert r["unknown_names"] == [] and r["failed"] == [] and r["row_outcomes"]["written"] == 1
    for text in (agent_text.IMPORT_RULE, agent_text.IMPORT_DESCRIPTION):
        assert "Back Squat" not in text and "Barbell Row" not in text


# Fix round 2 on 9052e73: the long import rule ran the instructions past what Claude Code delivers. The rule sends a
# model to import_entries' own description, which holds the guards.
IMPORT_RULE_MOST = 550  # characters: the ruling aims at 450


def test_the_import_rule_is_in_the_instructions_after_the_cardio_rule():
    from . import text_rules as tr

    text, rule = agent_text.INSTRUCTIONS, agent_text.IMPORT_RULE
    assert "Importing: " + rule + " Deleting: " in text
    assert text.index(mcp_server.CARDIO_RULE) < text.index(rule) < text.index(mcp_server.DELETE_RULE)
    assert len(rule) <= IMPORT_RULE_MOST, len(rule)
    for words in ("Read import_entries' page first", "Its first call is a preview: show it",
                  "write, with dry_run false, only on the person's yes"):
        assert words in rule, words
    for words in ("send the same rows with dry_run false and that token", "never converted, and name the unit",
                  "Search list_exercises for each lift and activity", "never pick one on a guess"):
        assert words in agent_text.IMPORT_DESCRIPTION, words
    assert "Claude" not in rule and ";" not in rule and "Settings" not in rule
    assert tr.check(rule, tr.CLAUDE) == []
    assert not [s for s in sentences(rule) if sends_to_a_page(s)]


# Claude Code's documented cap: "Claude Code cuts a tool description or server instructions that run past these
# default limits, and Claude sees only the text before the cut: Server instructions, and the description of a tool
# that loads upfront: 4,096 characters." (2,048 before v2.1.296.) The evals run through Claude Code.
CLAUDE_CODE_TEXT_CAP = 4_096


def test_the_instructions_and_every_description_fit_claude_codes_cap(http):
    init = rpc(http, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "test", "version": "0"}}, token=sign())
    instructions = init.json()["result"]["instructions"]
    assert len(instructions) <= CLAUDE_CODE_TEXT_CAP, len(instructions)
    assert instructions.endswith(PLAN_LINE_SENTENCE)  # what comes last still arrives whole
    over = {t["name"]: len(t["description"]) for t in tool_list(http, sign())
            if len(t["description"]) > CLAUDE_CODE_TEXT_CAP}
    assert over == {}


def test_an_imported_row_of_every_kind_reads_back_through_mcp_as_import(http):
    """Rows of all five kinds imported through MCP, then read with every function that shows an entry: each result
    passes its schema at every depth, and wherever it says who logged a row, it says import."""
    token, today = import_person(http)
    set_switch(one_user().id, "log_delete")
    assert "error" not in services.set_delete_in_chat(one_user().id, "chat")  # 2026-12-15, delete by link: chat mode
    on = {n: (today - timedelta(days=n)).isoformat() for n in (1, 2, 3)}
    rows = [{"kind": "bodyweight", "date": on[2], "weight": 80.5},
            {"kind": "measurement", "date": on[2], "measurement_kind": "waist", "value": 84.5},
            {"kind": "lift_session", "date": on[3], "sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5,
                                                             "times": 3}]},
            {"kind": "food_entry", "date": on[2], "entries": [{"description": "Oats", "kcal": 350, "meal": "breakfast"}]},
            {"kind": "cardio_entry", "date": on[1], "exercise": "Treadmill Walk", "minutes": 30, "distance": 2.5}]
    brought = {"rows": rows, "weight_unit": "kg", "distance_unit": "km", "length_unit": "cm"}
    shown = ok(http, token, "import_entries", brought)  # a write is of rows shown (docs/rebirth.md, Stage 9, P1)
    assert ok(http, token, "import_entries", {**brought, "dry_run": False, "token": shown["token"]})[
        "row_outcomes"]["written"] == 5
    seen: list[tuple[str, dict]] = []

    def read(name: str, arguments: dict | None = None) -> dict:
        with models_held() as held:
            result = ok(http, token, name, arguments)
        [model] = held
        model.model_validate(result)
        assert unmodelled(result, model, name) == set(), name
        seen.append((name, result))
        return result

    log = read("get_log", {"days": 14})
    day = {d["date"]: d for d in log["days"]}
    assert [s["logged_by"] for s in day[on[3]]["sessions"]] == ["import"]
    [weighed] = day[on[2]]["readings"]  # a day keeps each weigh-in (docs/rebirth.md, What a switched entry has)
    assert weighed["logged_by"] == "import"
    assert [m["logged_by"] for m in day[on[2]]["measurements"]] == ["import"]
    assert [c["logged_by"] for c in day[on[1]]["cardio"]] == ["import"]
    food = day[on[2]]["food"]["meals"]["breakfast"]
    assert [(e["description"], e["source"], e["estimated"]) for e in food] == [("Oats", "you_said", False)]
    ids = {"lift_session": day[on[3]]["sessions"][0]["id"], "bodyweight": weighed["id"],
           "measurement": day[on[2]]["measurements"][0]["id"], "food_entry": food[0]["id"],
           "cardio_entry": day[on[1]]["cardio"][0]["id"]}
    assert read("get_trends")["bodyweight"]["now"] == 80.5
    assert [line["exercise"] for line in read("get_progress")["lifts"]] == ["Back Squat"]
    assert read("get_progress", {"exercise": "Back Squat"})["lift"]["sessions"] == 1
    assert len(read("get_progress", {"exercise": "Treadmill Walk"})["cardio"]["sessions"]) == 1
    assert read("find_food", {"query": "Oats"})["recent"] == []  # an imported entry is not one of the person's own
    ok(http, token, "set_goal", {"kind": "bodyweight", "target_value": 75,
                                 "target_date": (today + timedelta(days=60)).isoformat()})
    goals = read("get_goals")  # fix round 3: the goal starts from the imported weigh-in
    assert [(g["kind"], g["start_value"]) for g in goals["goals"]] == [("bodyweight", 80.5)]
    changes = {"lift_session": {"notes": "Edited"}, "bodyweight": {"kg": 81}, "measurement": {"value": 85},
               "food_entry": {"kcal": 360}, "cardio_entry": {"minutes": 31}}
    for kind, entry_id in ids.items():
        edited = read("edit_entry", as_it_is(kind, entry_id, **changes[kind]))
        code = read("delete_entry", as_it_is(kind, entry_id))["confirm"]  # switch decision 7: two calls
        entries = [edited["before"], edited["after"],
                   read("delete_entry", as_it_is(kind, entry_id, confirm=code))["entry"],
                   read("restore_entry", as_it_is(kind, entry_id))["entry"]]
        # A food entry's shape carries no logged_by anywhere (FoodEntryOut, food.entry_dict): its tag says who
        # supplied the number instead. Every other kind says import, before and after the edit, deleted and back.
        want = [None] * 4 if kind == "food_entry" else ["import"] * 4
        assert [e.get("logged_by") for e in entries] == want, kind
        assert [e["deleted_at"] is None for e in entries] == [True, True, False, True], kind
    assert {v for _, result in seen for v in logged_by_values(result)} == {"import"}
    assert {name for name, result in seen if logged_by_values(result)} == {"get_log", "edit_entry", "delete_entry",
                                                                           "restore_entry"}

def test_can_and_cant_states_the_import_as_built():
    from app.services import imports

    text = " ".join(CAN_AND_CANT.read_text(encoding="utf-8").split())
    for words in ("`import_entries`", "marked `import` in `logged_by`", "With `dry_run` true or left out, nothing is "
                  "written", "`dry_run` is true, false or left out: any other value is refused",
                  "lb x 0.45359237, st x 6.35029318 (14 lb), mi x 1.609344, in x 2.54", "A row's `speed` is in the call's distance unit an hour",
                  f"| Rows a call | {imports.ROWS[0]} to {imports.ROWS[1]} |",
                  "| Sets and food entries a call | 1,000 at most, together |",
                  "| Imported rows in any 24 hours | 50,000 written, deleted ones counted,", "166 days",
                  "They can be wrong. \"Squat (Barbell)\" is read as Back Squat.", "The assistant cannot undo an import as a whole. The person can,",
                  "remembered by its own content and date", "it comes back on its first day",
                  "If they edit it, delete it, and the same file is sent again, it comes back too",
                  "a later export holds fewer entries for that first day",
                  "| Edited an imported row | Already there: the edit stands |",
                  "| Moved an imported row to another date | Already there: not written again on its first date |",
                  # The fix round on 7e95ee9.
                  "A unit is never assumed.", "is refused whole with `missing_unit`, a preview too",
                  "food alone needs none", "A unit sent that no row needs is taken.",
                  "A row the rules refuse fails alone, and the other rows go in.",
                  "refused whole before Spotter reads it: nothing is written. It still counts toward the write limit.",
                  "What the assistant reads does not mark an imported food entry as imported",
                  "The export does: `food_entries.csv` says `import`.",
                  # Fix round 2 on 9052e73: what the long rule said, kept here beside the function's description.
                  "The server instructions carry only the guards", "Rows go oldest first, with one day's rows of a "
                  "kind in the same call", "none is left out for its age.",
                  "the assistant asks the person once per name which listed name it is, whether to keep it as their own "
                  "exercise, or whether to leave it out.",
                  "It never leaves a lift out without saying so.", "From a phone's health store, one value a day",
                  "such as Breakfast from the old app",
                  # Fix round 3.
                  "Each answer holds after a change of time zone too.",
                  "| Changed their time zone, and the rows carry timestamps in UTC | Already there, on the date they were "
                  "first written on |",
                  "The same file brings back no other imported entry",
                  "sent again after the person changed their time zone, it is known by its moment, and nothing is "
                  "written twice",
                  "A timestamp with its own offset, such as +05:30, keeps its own date, and so does a plain date: "
                  "neither moves.",
                  "They also run out first for lifting sent with one item a set and more than 5 sets a session.",
                  "the assistant asks the person once which meal such totals go under. Logging food never asks which meal.",
                  "never estimated for an import. A food entry with no calories is left out, and the assistant tells the "
                  "person how many.",
                  "When the export does not say which unit it uses, the assistant asks the person. One call names one unit "
                  "for each quantity: rows in another unit go in a separate call."):
        assert words in text, words
    assert (imports.ITEMS_MAX, imports.IMPORT_LIMIT, imports.IMPORT_HOURS) == (1_000, 50_000, 24)


# ---------------------------------------------------------------- fix round 3: the review's items

def test_the_row_date_says_what_a_timestamp_takes(http):
    """V1: "A timestamp keeps its own date." was false for one in UTC, which takes the person's own date."""
    row = registered_tools(http)["import_entries"]["inputSchema"]["$defs"]["BoundImportRow"]
    date_text = row["properties"]["date"]["description"]
    for words in ("A timestamp with a non-zero offset keeps its own date.",
                  "One in UTC, ending Z or +00:00, is moved to the person's own date in their time zone.",
                  "Any number of years back, never after today."):  # docs/rebirth.md, Stage 9, package P1
        assert words in date_text, words
    assert "A timestamp keeps its own date." not in date_text


def test_the_import_cap_holds_through_mcp(http):
    """50,000 imported rows in any 24 hours (docs/rebirth.md, Stage 9, P6 package C). At 49,999 held a preview of two
    says the yes writes what fits now and the rest later, and one row still goes in. The yes to two past it is accepted
    whole: nothing is written in the call."""
    from sqlalchemy import insert

    from app.models import IMPORTED
    from tests.live import FoodEntry

    token, today = import_person(http)
    account = one_user().id
    at = db.utcnow()
    with db.session_scope() as session:
        session.execute(insert(FoodEntry), [
            {"id": new_id, "revision": 1, "zone": "Asia/Kolkata", "user_id": account,
             "date": today - timedelta(days=600), "meal": "snack", "description": f"x{i}", "kcal": 1,
             "source": "you_said", "estimated": False, "logged_by": IMPORTED, "dedupe_key": "k", "created_at": at,
             "updated_at": at, "deleted_at": at if i % 2 else None}
            for i, new_id in enumerate(weight_store.allocate_many(session, "food_entry", 49_999))])
    rows = [{"kind": "bodyweight", "date": (today - timedelta(days=n)).isoformat(), "weight": 80} for n in (1, 2, 3)]

    def write(rows: list, token_of: dict) -> dict:
        return ok(http, token, "import_entries", {"rows": rows, "weight_unit": "kg", "dry_run": False,
                                                  "token": token_of["token"]})
    preview = ok(http, token, "import_entries", {"rows": rows[:2], "weight_unit": "kg"})
    assert (preview["imported_last_24h"], preview["within_import_limit"]) == (49_999, False)
    assert "on a yes, Spotter writes what fits now and the rest by itself later" in preview["note"]
    held = entry_rows()
    one = write(rows[2:], ok(http, token, "import_entries", {"rows": rows[2:], "weight_unit": "kg"}))
    assert one["within_import_limit"] is True and one["row_outcomes"]["written"] == 1 and entry_rows() == held + 1
    accepted = write(rows[:2], ok(http, token, "import_entries", {"rows": rows[:2], "weight_unit": "kg"}))
    assert accepted["accepted"] is True and accepted["within_import_limit"] is False and entry_rows() == held + 1
