"""Stage 11, B7 rule 9: a form belongs to the site that drew it. A page drawn before the stores switch and sent after is
refused as a form out of date, whatever the form and whether or not it was sent before, and nobody is signed out.

Each test starts on a copy of one migrated database with nothing switched, signs a person in there, moves the database
with the command itself (app/move.py) and goes on with the same cookie on an app set for the new stores. The routes are
read off the app, so a form added later is in the walk. Synthetic data; no network."""

import re
import shutil
from functools import cache
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import config, csrf, db, exercises, move, services, web, web_auth, weight_store
from app.models import User
from tests.conftest import TEST_DIR
from tests.test_mcp import every_table
from tests.test_rebirth_plans import _migrated
from tests.test_web import (  # noqa: F401 - fixtures
    only_user, plant_session, seam, session_of, sign_in, today_of, web_client,
)

FIELDS = ("weight_writer", "measure_writer", "activity_writer", "food_writer", "plan_writer", "memory_writer")
TOKEN = re.compile(r'name="csrf_token" value="([^"]+)"')
OUT_OF_DATE = "This form could not be checked, so nothing was changed."
FILL = {"date": None, "kind": "bodyweight"}  # any other part of an address is an id
ENDS = ("/sign-out", "/settings/delete")  # the posts that end the session, sent last and in this order
FILLED = {"operator_name": "Asha Example", "operator_city": "Testpur", "operator_state": "Teststate",
          "contact_email": "help@example.com"}  # without them the choices page takes no post

pytestmark = pytest.mark.old_side  # it starts before the move, and goes with app/move.py


@cache
def _bare_file():
    _migrated(TEST_DIR, "across.db")
    return TEST_DIR / "across.db"


class Sites:
    """One database and the app before the move and after it."""

    def __init__(self, url, web_client):
        self.url, self.web_client = url, web_client

    def before(self):
        client = self.web_client(database_url=self.url, **FILLED)
        with db.session_scope() as s:
            exercises.sync(s)
        return client

    def moved(self, session: dict, writer="stores-1"):
        """The app on the new stores, asked with this session's cookie."""
        db.dispose()
        engine = db.make_engine(self.url)
        try:
            code, lines = move.move(engine, writer=writer)
        finally:
            engine.dispose()
        assert code == 0, lines
        client = self.web_client(database_url=self.url, rebuild_enabled=True, **dict.fromkeys(FIELDS, writer),
                                 **FILLED)
        plant_session(client, session)
        return client


@pytest.fixture
def sites(tmp_path, web_client):
    previous = config.get_settings()
    copy = shutil.copyfile(_bare_file(), tmp_path / "site.db")
    try:
        yield Sites("sqlite:///" + copy.as_posix(), web_client)
    finally:
        db.dispose()
        config.use_settings(previous)


@pytest.fixture(autouse=True)
def no_account_is_deleted_at_the_provider(monkeypatch):
    gone = []

    async def deleted(subject):
        gone.append(subject)

    monkeypatch.setattr(web_auth, "delete_identity", deleted)
    return gone


def signed_in(sites):
    """(the app before the move, its session, the person's id), the person in with a time zone."""
    client = sites.before()
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.update_settings(uid, {"time_zone": "UTC"}, "web")
    assert client.get("/settings").status_code == 200
    return client, session_of(client), uid


def token_of(page) -> str:
    assert page.status_code == 200, page.text[:300]
    return TOKEN.search(page.text).group(1)


def posts(client) -> list[str]:
    """The address of every form the app takes, off its own route table."""
    paths = [r.path for r in client.app.routes if "POST" in (getattr(r, "methods", None) or ())]
    fill = {**FILL, "date": today_of(only_user()).isoformat()}
    out = [re.sub(r"\{(\w+)\}", lambda m: fill.get(m.group(1), "1"), path) for path in paths]
    return sorted(out, key=lambda path: (ENDS.index(path) if path in ENDS else -1, path))


def readings() -> list[float]:
    with db.new_session() as s:
        return [r.kg for r in s.scalars(select(weight_store.Weight).where(weight_store.Weight.deleted_at.is_(None)))]


def test_every_form_drawn_before_the_move_is_refused_after_it_and_nobody_is_signed_out(sites):
    _, session, uid = signed_in(sites)
    client = sites.moved(session)
    addresses = posts(client)
    assert len(addresses) >= 35 and {"/consent", "/settings/import", *ENDS} <= set(addresses)
    before = every_table()
    for address in addresses:  # the old form itself is each one's first request: no page was opened since
        plant_session(client, session)
        r = client.post(address, data={"csrf_token": session["csrf"], "key": "an-old-form-key-01"})
        assert r.status_code == 403 and OUT_OF_DATE in r.text, address
        assert session_of(client)[web.USER] == uid, address
    assert every_table() == before


def test_the_page_drawn_again_works_for_every_form(sites, seam, no_account_is_deleted_at_the_provider):
    _, session, uid = signed_in(sites)
    client = sites.moved(session)
    addresses = posts(client)
    fresh = token_of(client.get("/settings"))
    assert fresh != session["csrf"] and session_of(client)[web.USER] == uid
    for address in addresses:
        if address == "/settings/delete":  # /sign-out has just ended the session
            client.cookies.clear()
            sign_in(client)
            fresh = token_of(client.get("/settings"))
        r = client.post(address, data={"csrf_token": fresh})
        assert OUT_OF_DATE not in r.text and r.status_code != 403, (address, r.status_code)
    assert tuple(addresses[-2:]) == ENDS and no_account_is_deleted_at_the_provider


def test_a_weigh_in_sent_before_the_move_and_again_after_it_replaces_nothing(sites):
    client, session, uid = signed_in(sites)
    address = f"/day/{today_of(only_user()).isoformat()}/weigh-in"
    old = {"csrf_token": session["csrf"], "key": "a-form-key-0001", "kg": "77"}
    assert client.post(address, data=old).status_code == 303
    client = sites.moved(session)
    assert "error" not in services.log_bodyweight(uid, {"kg": 78}, "web")
    assert client.post(address, data=old).status_code == 403
    assert readings() == [78]


def test_a_weigh_in_from_the_page_drawn_again_is_saved(sites):
    _, session, _ = signed_in(sites)
    client = sites.moved(session)
    address = f"/day/{today_of(only_user()).isoformat()}"
    sent = {"csrf_token": token_of(client.get(address)), "key": "a-form-key-0003", "kg": "77", "mode": "reading"}
    assert client.post(f"{address}/weigh-in", data=sent).status_code == 303
    assert readings() == [77]


def test_a_setting_sent_before_the_move_and_again_after_it_changes_nothing(sites):
    client, session, uid = signed_in(sites)
    old = {"csrf_token": session["csrf"], "key": "a-form-key-0002", "delete_in_chat": "chat"}
    assert client.post("/settings/delete-confirm", data=old).status_code == 303
    assert services.set_delete_in_chat(uid, "page")["changed"]
    client = sites.moved(session)
    assert client.post("/settings/delete-confirm", data=old).status_code == 403
    with db.new_session() as s:
        assert s.get(User, uid).delete_in_chat is False


def test_a_new_person_held_at_the_choices_page_opens_it_again_and_goes_on(sites):
    client = sites.before()
    assert sign_in(client, agree=False).headers["location"].endswith("/consent")
    session = session_of(client)
    assert web.NEW_SUBJECT in session
    client = sites.moved(session)
    boxes = {"terms": "yes", "health": "yes", "assistant": "yes"}
    assert client.post("/consent", data={**boxes, "csrf_token": session["csrf"]}).status_code == 403
    assert session_of(client)[web.NEW_SUBJECT] == session[web.NEW_SUBJECT]
    r = client.post("/consent", data={**boxes, "csrf_token": token_of(client.get("/consent"))})
    assert r.status_code == 303 and session_of(client)[web.USER] == only_user().id


def test_a_session_on_the_new_stores_keeps_one_token_from_page_to_page(sites):
    _, session, _ = signed_in(sites)
    client = sites.moved(session)
    first = token_of(client.get("/settings"))
    assert first == token_of(client.get("/goals")) == session_of(client)["csrf"]
    client.cookies.clear()
    sign_in(client)  # a sign-in there makes its own, marked
    session = session_of(client)
    assert csrf.MARK.search(session["csrf"]) and set(session) == {web.USER, web.PROVIDER_SESSION, web.SIGNED_IN_AT, "csrf"}


def test_a_form_of_another_writer_is_refused_and_so_is_one_with_no_writer_left(sites, monkeypatch):
    _, session, uid = signed_in(sites)
    client = sites.moved(session)
    client.get("/settings")
    marked = session_of(client)
    with monkeypatch.context() as m:  # the same random part, with the mark another writer's site would give it
        m.setattr(csrf, "get_settings", lambda: SimpleNamespace(weight_writer="stores-0"))
        other = csrf.MARK.sub(csrf._mark(), marked["csrf"])
    plant_session(client, {**marked, "csrf": other})
    assert client.post("/settings/targets", data={"csrf_token": other}).status_code == 403
    plain = sites.web_client()  # nothing switched, on the test database, where that account is not
    with db.session_scope() as s:
        s.add(User(id=uid, provider="workos", subject="user_01WEB"))
    plant_session(plain, marked)
    assert plain.post("/sign-out", data={"csrf_token": marked["csrf"]}).status_code == 403


def test_with_nothing_switched_the_session_holds_what_it_held(sites):
    client, session, uid = signed_in(sites)
    assert set(session) == {web.USER, web.PROVIDER_SESSION, web.SIGNED_IN_AT, "csrf"}
    planted = {web.USER: uid, web.SIGNED_IN_AT: session[web.SIGNED_IN_AT], "csrf": "t"}
    plant_session(client, planted)
    assert token_of(client.get("/settings")) == "t" and session_of(client) == planted
    r = client.post("/settings/targets", data={"csrf_token": "t", "calorie_target_kcal": "2200"})
    assert r.status_code == 303 and session_of(client) == planted
