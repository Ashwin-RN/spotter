"""Shared test setup. Tests make their own RSA keys, serve their own key set and sign their own tokens.

No test touches the network: every app is built with FakeProvider.fetch in place of the real fetch,
and FakeProvider fails the test if anything asks it for an address outside the fake provider.

The database is a temporary SQLite file for this pytest process, built once by running the migrations
(never from the models) and moved to the stores the site uses, as the live one is. A test that needs a file of its
own has one from new_database, a copy of what the migrations built, or from live_database, a copy of that one moved.
Every test starts with empty tables and the exercise list synced, and with the running settings pointing at the
process's file. tests/live.py has the rows of a record for a test that puts them in by hand.

A test marked old_side is about the stores of before the move. It gets the file as the migrations built it, with
nothing switched, and goes with the code it is about (docs/contracts/figures-phase-2.md, S2 to S5).
"""

import asyncio
import itertools
import json
import logging
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

import jwt
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import make_url, select
from starlette.testclient import TestClient

from app import calllog, config, db, exercises, fitness_store, weight_store
from app.config import ROOT, Settings
from app.main import create_app
from app.models import Base, User
from app.services import consent
from app.services.common import lock_statement

DOMAIN = "example.authkit.app"
ISSUER = f"https://{DOMAIN}"
RESOURCE = "https://spotter.example.app/mcp"
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}

TEST_DIR = Path(tempfile.mkdtemp(prefix="spotter-test-"))
TEST_DATABASE_URL = f"sqlite:///{(TEST_DIR / 'test.db').as_posix()}"

WRITER = "candidate"  # the one writer the tests' databases are moved to
LIVE = {"rebuild_enabled": True, **{setting: WRITER for _, _, setting in weight_store.DOMAINS}}
BEFORE_THE_MOVE = {"rebuild_enabled": False, **{setting: None for _, _, setting in weight_store.DOMAINS}}
_side = LIVE  # what settings() gives: BEFORE_THE_MOVE while a test marked old_side runs


def pytest_configure(config):
    config.addinivalue_line("markers", "old_side: about the stores of before the move; it goes with their code")


class Key:
    def __init__(self, kid: str):
        self.kid = kid
        self.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.private_pem = self.private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        self.public_pem = self.private.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    def jwk(self) -> dict[str, Any]:
        return {**jwt.algorithms.RSAAlgorithm.to_jwk(self.private.public_key(), as_dict=True),
                "kid": self.kid, "use": "sig", "alg": "RS256"}


SIGNING_KEY = Key("key-1")
OTHER_KEY = Key("key-2")  # not in the served key set unless a test adds it


def claims(**overrides: Any) -> dict[str, Any]:
    now = int(time.time())
    base = {"iss": ISSUER, "aud": RESOURCE, "sub": "user_01TEST", "exp": now + 600, "iat": now,
            "client_id": "client_01TEST", "scope": "openid profile email"}
    base.update(overrides)
    return {k: v for k, v in base.items() if v is not None}


def sign(payload: dict[str, Any] | None = None, key: Key = SIGNING_KEY, kid: str | None = None, *,
         seed: bool = True) -> str:
    """A token for payload, signed with key. With seed (consent-and-policy.md, seam edit 1), the person it names has
    an agreed account before the token is used: see _seed. seed=False signs only."""
    payload = payload or claims()
    token = jwt.encode(payload, key.private_pem, algorithm="RS256", headers={"kid": kid or key.kid})
    if seed:
        _seed(payload.get("sub"))
    return token


# Set by the session fixture _database once the migrations have built the test database, and cleared at its end.
_database_up = False


def _seed(sub: Any) -> None:
    """The subject's user row, made with the three yeses through the consent service when it has none (decision 33):
    only for a non-empty string subject, while the running settings' database is the test database and _database has
    migrated it. Otherwise nothing, so a token signed at import time seeds nothing and no database file is made. A row
    already there is left exactly as it is, yeses or none. No error is swallowed: a fault here fails the test."""
    if not (_database_up and isinstance(sub, str) and sub.strip()):
        return
    running = config.get_settings()
    if running.database_url != TEST_DATABASE_URL:
        return
    if _find(running.auth_provider, sub.strip()) is None:
        _agree(_insert({"provider": running.auth_provider, "subject": sub.strip(), "time_zone": "UTC"}))


def _find(provider: str, subject: str) -> User | None:
    with db.session_scope() as session:
        return session.scalar(select(User).where(User.provider == provider, User.subject == subject))


def _insert(values: dict[str, Any]) -> User:
    """A user row, inserted as make_user always has: the three times now, and the values given."""
    now = db.utcnow()
    with db.session_scope() as session:
        user = User(**{"created_at": now, "updated_at": now, "last_seen_at": now, **values})
        session.add(user)
    return user


def _agree(user: User) -> None:
    """The three yeses, through the real consent service."""
    done = consent.agree(user.id, consent.BOXES)
    assert "error" not in done and done["changed"] == list(consent.BOXES), done


class FakeProvider:
    """Stands in for the provider: its key set, its metadata and its userinfo endpoint."""

    def __init__(self) -> None:
        self.keys = [SIGNING_KEY]
        self.calls: list[str] = []
        self.sent_headers: list[dict[str, str]] = []
        # As the real provider has it: the userinfo address is only in the OpenID discovery document.
        self.openid: dict[str, Any] | Exception = {"issuer": ISSUER, "userinfo_endpoint": f"{ISSUER}/oauth2/userinfo"}
        self.metadata: dict[str, Any] = {"issuer": ISSUER, "userinfo_endpoint": None}
        self.userinfo: dict[str, Any] | Exception = {"sub": "user_01TEST", "email": "asha@example.com",
                                                     "name": "Asha Test"}
        self.fail_jwks = False

    async def fetch(self, url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
        self.calls.append(url)
        self.sent_headers.append(dict(headers or {}))
        if url == f"{ISSUER}/oauth2/jwks":
            if self.fail_jwks:
                raise OSError("provider down")
            return {"keys": [k.jwk() for k in self.keys]}
        if url == f"{ISSUER}/.well-known/openid-configuration":
            if isinstance(self.openid, Exception):
                raise self.openid
            return json.loads(json.dumps(self.openid))
        if url == f"{ISSUER}/.well-known/oauth-authorization-server":
            return json.loads(json.dumps(self.metadata))
        if url == f"{ISSUER}/oauth2/userinfo":
            if isinstance(self.userinfo, Exception):
                raise self.userinfo
            return self.userinfo
        raise AssertionError(f"a test fetched an address outside the fake provider: {url}")

    def count(self, suffix: str) -> int:
        return sum(1 for u in self.calls if u.endswith(suffix))


def settings(**overrides: Any) -> Settings:
    """The settings of a test's app: the stores as its database has them. A test that names any of the switches or
    writers names every one its own database has: none is added to them."""
    stores = {} if LIVE.keys() & overrides.keys() else _side
    values = {"authkit_domain": DOMAIN, "mcp_resource_url": RESOURCE, "auth_debug": False,
              "database_url": TEST_DATABASE_URL, **stores}
    values.update(overrides)
    return Settings(**values)


def alembic_config(database_url: str) -> Config:
    """Alembic, pointed at this address, using the repo's own alembic.ini and migrations."""
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["database_url"] = database_url
    cfg.attributes["skip_logging"] = True  # leave the test run's loggers alone
    return cfg


_built: dict[str, bytes] = {}  # by revision, the whole file the migrations built for it in this process


def new_database(database_url: str, revision: str = "head") -> None:
    """A new SQLite file at this address, at this revision: what a fixture, or any set-up that needs a database, calls.
    The migrations run the first time this process asks for the revision, on a file of its own that alembic has closed;
    that file's bytes are kept, and each new database is written from them. The revision alone names them: no setting,
    clock or variable changes what a migration writes (tests/test_new_database.py).

    A test about migrating calls alembic's own command for each step it is about (up, down, over rows, the text of the
    SQL): that runs the migrations every time."""
    path = Path(make_url(database_url).database)
    assert not path.exists() or path.stat().st_size == 0, f"{path.name} holds a database: new_database only makes one"
    if revision not in _built:
        with tempfile.TemporaryDirectory(dir=TEST_DIR, ignore_cleanup_errors=True) as folder:
            file = Path(folder) / "built.db"
            command.upgrade(alembic_config(f"sqlite:///{file.as_posix()}"), revision)
            beside = [p.name for p in Path(folder).iterdir() if p != file]
            assert beside == [], f"the built database is not closed and whole: {beside}"  # a journal, a write-ahead file
            _built[revision] = file.read_bytes()
    path.write_bytes(_built[revision])


def move(database_url: str) -> None:
    """Every store of this database switched to WRITER, all at once, as app/move.py does. Each kind's numbers begin
    at 1: nothing was in the old tables."""
    engine = db.make_engine(database_url)
    areas = fitness_store.areas()
    try:
        with weight_store.exclusive(engine, (weight_store.writer.name, *(t for a in areas for t in a.retired))) as c:
            for area in areas:
                weight_store.switch(c, area, WRITER, dict.fromkeys(area.old, 0))
    finally:
        engine.dispose()


def live_database(database_url: str) -> None:
    """new_database, moved to the stores the site uses. Moved once a process, then written from its bytes."""
    if "live" not in _built:
        with tempfile.TemporaryDirectory(dir=TEST_DIR, ignore_cleanup_errors=True) as folder:
            file = Path(folder) / "moved.db"
            url = f"sqlite:///{file.as_posix()}"
            new_database(url)
            move(url)
            _built["live"] = file.read_bytes()
    path = Path(make_url(database_url).database)
    assert not path.exists() or path.stat().st_size == 0, f"{path.name} holds a database: live_database only makes one"
    path.write_bytes(_built["live"])


def _take_side(side: dict) -> None:
    """The process's database file on this side: written again only when the last test was on the other."""
    global _side
    if side is _side:
        return
    _side = side
    db.dispose()  # Windows keeps the file locked while a connection is open
    (TEST_DIR / "test.db").unlink()
    (live_database if side is LIVE else new_database)(TEST_DATABASE_URL)


@pytest.fixture(scope="session", autouse=True)
def _database():
    """Build the test database once, by migration, and move it."""
    global _database_up
    config.use_settings(settings())
    live_database(TEST_DATABASE_URL)
    _database_up = True
    yield
    _database_up = False
    db.dispose()  # Windows keeps the file locked while a connection is open
    config.use_settings(None)
    shutil.rmtree(TEST_DIR, ignore_errors=True)


@pytest.fixture(autouse=True)
def _inline_sweep(monkeypatch):
    """The call log's sweep runs inside the call that finished, as it did before it ran beside the calls (contract
    hardening.md, D8), so every test sees the order it always had: tests/test_hardening.py puts the thread back
    where it tests it. And no retry time a failing sweep left in one test holds back the next."""
    monkeypatch.setattr(calllog, "start_sweep", calllog.sweep)
    calllog._retry = calllog._retry_keys = calllog._swept = calllog._swept_keys = None


@pytest.fixture(autouse=True)
def _empty_tables(_database, request):
    """Every test starts from empty tables, each kind's numbers from 1, the exercise list synced, and the test
    settings running."""
    _take_side(BEFORE_THE_MOVE if request.node.get_closest_marker("old_side") else LIVE)
    config.use_settings(settings())
    with db.get_engine().begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            if table is not weight_store.writer:
                connection.execute(table.delete())
        connection.execute(weight_store.writer.update().values(last_id=0))
    with db.session_scope() as session:
        exercises.sync(session)
    yield
    config.use_settings(settings())


@pytest.fixture
def app_settings() -> Settings:
    """The settings the code under test is running with: the test database and the fake provider."""
    return config.get_settings()


@pytest.fixture
def db_session():
    """A database session on the test database, closed at the end of the test."""
    session = db.new_session()
    try:
        yield session
    finally:
        session.close()


_subjects = itertools.count(1)


@pytest.fixture
def make_user():
    """make_user(subject=..., agreed=True, **fields) returns the subject's user row if it has one, else inserts one
    and returns it. The subject defaults to a fresh one, with no lookup; the provider comes from the running settings
    and the time zone is UTC: an entry of a person with none is refused.
    With agreed (consent-and-policy.md, seam edit 2), a row it inserts gets the three yeses through the consent
    service; agreed=False leaves it with none, for a refusal or a legacy account."""

    def make(subject: str | None = None, *, agreed: bool = True, **fields: Any) -> User:
        values = {"provider": config.get_settings().auth_provider,
                  "subject": subject or f"user_{next(_subjects):04d}", "time_zone": "UTC"}
        values.update(fields)
        if subject:
            found = _find(values["provider"], values["subject"])
            if found is not None:
                return found
        user = _insert(values)
        if agreed:
            _agree(user)
        return user

    return make


@pytest.fixture
def token_for():
    """token_for(sub, **claims) signs a valid token for that subject with the test key."""

    def make(sub: str = "user_01TEST", **extra: Any) -> str:
        return sign(claims(sub=sub, **extra))

    return make


@pytest.fixture
def logs(caplog):
    """caplog that also sees Spotter's own logger, which writes through its own handler and does not
    propagate. Captures every logger at DEBUG."""
    caplog.set_level(logging.DEBUG)
    spotter = logging.getLogger("spotter")
    spotter.addHandler(caplog.handler)
    try:
        yield caplog
    finally:
        spotter.removeHandler(caplog.handler)


@pytest.fixture
def provider() -> FakeProvider:
    return FakeProvider()


def started(client: TestClient) -> TestClient:
    """The client once its app's start-up retry has ended (main.finish_deletes_at_start). Until then an account a test
    marks for deletion can be finished under it."""
    task = client.app.state.delete_retry

    async def done() -> None:
        await asyncio.wait_for(asyncio.shield(task), 10)

    client.portal.call(done)
    return client


@pytest.fixture
def make_client(provider):
    """Builds a running app (lifespan started, its start-up retry over) from settings; closes every one at the end of
    the test."""
    opened: list[TestClient] = []

    def make(**overrides: Any) -> TestClient:
        client = TestClient(create_app(settings(**overrides), fetch=provider.fetch))
        client.__enter__()
        opened.append(client)
        return started(client)

    yield make
    for client in opened:
        client.__exit__(None, None, None)


@pytest.fixture
def http(make_client) -> TestClient:
    return make_client()


def rpc(client: TestClient, method: str, params: dict | None = None, token: str | None = None, id_: int = 1):
    headers = dict(HEADERS)
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    return client.post("/mcp", headers=headers,
                       json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}})


def lock_sql(user_id: int = 1) -> str:
    """The lock on the person's row as the running engine sends it, whitespace squashed."""
    engine = db.get_engine()
    return " ".join(str(lock_statement(engine.dialect.name, user_id).compile(dialect=engine.dialect)).split())


def whoami(client: TestClient, token: str) -> dict[str, Any]:
    r = rpc(client, "tools/call", {"name": "whoami", "arguments": {}}, token=token)
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert result["isError"] is False, result
    return result["structuredContent"]
