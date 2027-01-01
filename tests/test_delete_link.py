"""A delete confirmed on a Spotter page (BACKLOG DELETE-LINK, the owner's go of 2026-12-15).

By default a delete through an assistant never deletes: the first call is a preview with a link to the page where the
person presses Delete, and any confirm is refused with confirm_on_page. A Settings choice lets the person confirm in the
chat instead, where the two calls of the switch contract stand as they were. Calls go through the real HTTP path, as in
tests/test_switch.py; the page through the web client, as in tests/test_web.py. No test reaches the network: the web
client's provider and seam are the fakes tests/test_web.py sets up.
"""

import re
from datetime import timedelta
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from alembic import command
from sqlalchemy import inspect, select
from sqlalchemy import text as sql_text

from app import agent_text, db, formatting, links, mcp_server, services, users, web
from app.db import make_engine
from app.mcp_schemas import DeleteEntryResult
from app.models import CallLog, User
from app.services import common, entries
from app.services.account import NEVER_SETTABLE

from . import signed_in
from .conftest import TEST_DIR, alembic_config, told
from .live import revision_of
from .test_idempotency import writer  # noqa: F401 - a fixture
from .test_mcp import failed, ok, set_switch
from .test_pieces_page import main_of
from .test_switch import KINDS, PREVIEW_NOTE, ends, live, make, named, preview, stored
from .test_web import SITE, client, location, only_user, post, seam, session_of, sign_in, web_client  # noqa: F401

pytestmark = pytest.mark.usefixtures("older_entries")  # 2026-12-28, undo that: what is deleted here is no fresh log

LINK_NOTE = ("Nothing was deleted. Show the person this entry and give them links.delete: they delete it on that page. "
             "Send no confirm: it deletes nothing on this account.")
ON_PAGE_FIX = "Send no confirm. Give the person links.delete: they delete the entry on that page."
RULE = ("Delete only the entry the person named. Several fit: ask which first, never call "
        "delete_entry on a guess. At once: notes, events (by about), on \"undo that\" all of that log. "  # 2026-12-28, undo that
        "Sets added or a correction: restore_entry, undo_edit. Else show the person the entry and its link, "
        "where they delete it. No link: ask, and delete only on a yes. Say what was deleted and that "
        "restore_entry brings it back. If the person did not want it deleted, restore it, and say they can turn "
        "deleting off on Settings.")
WARNING = 'With "In the chat", an AI that runs by itself could delete while you are not watching.'
# Where each kind's Delete button posts: the kind's own delete, which the day page, Foods and Routines draw.
ACTIONS = {"saved_food": "/foods/{}/delete", "routine": "/routines/{}/delete",
           "program": "/routines/program/{}/delete"}


def in_chat(account: int, on: bool = True) -> None:
    """Set where a delete is confirmed on the row directly, as the Settings page would."""
    with db.session_scope() as s:
        s.get(User, account).delete_in_chat = on


def path_of(address: str) -> str:
    return urlsplit(address).path


def action_of(kind: str, entry_id: int) -> str:
    return ACTIONS.get(kind, f"/entries/{kind}/{{}}/delete").format(entry_id)


# ---------------------------------------------------------------- the setting: default, migration, who sets it

def test_a_new_account_confirms_on_a_page(writer):
    _, _, account = writer
    with db.session_scope() as s:
        assert s.get(User, account).delete_in_chat is False
    assert User.__table__.c.delete_in_chat.nullable is False
    assert str(User.__table__.c.delete_in_chat.server_default.arg) == "false"


def test_0020_adds_the_column_as_false_for_every_account_and_comes_down_leaving_no_other_change():
    address = f"sqlite:///{(Path(tempfile.mkdtemp(dir=TEST_DIR)) / 'delete_link.db').as_posix()}"
    cfg = alembic_config(address)
    command.upgrade(cfg, "0019")
    engine = make_engine(address)
    stamp = "2026-12-15 09:00:00.000000"
    try:
        with engine.connect() as c:
            before = {t: [str(x) for x in inspect(c).get_columns(t)] for t in inspect(c).get_table_names()}
        with engine.begin() as c:
            c.execute(sql_text('INSERT INTO "user" (id, provider, subject, claude_can, created_at, updated_at, '
                               "last_seen_at) VALUES (7, 'test', 's7', 'log_delete', :t, :t, :t)"), {"t": stamp})
        engine.dispose()
        command.upgrade(cfg, "0020")
        with engine.connect() as c:
            found = {col["name"]: col for col in inspect(c).get_columns("user")}
            assert found["delete_in_chat"]["nullable"] is False
            assert c.execute(sql_text('SELECT id, delete_in_chat FROM "user"')).all() == [(7, 0)]
            assert c.execute(sql_text("SELECT version_num FROM alembic_version")).scalar() == "0020"
        with engine.begin() as c:
            c.execute(sql_text('INSERT INTO "user" (id, provider, subject, delete_in_chat, created_at, updated_at, '
                               "last_seen_at) VALUES (8, 'test', 's8', 1, :t, :t, :t)"), {"t": stamp})
        with pytest.raises(Exception, match="NOT NULL"), engine.begin() as c:
            c.execute(sql_text('UPDATE "user" SET delete_in_chat = NULL WHERE id = 7'))
        engine.dispose()
        command.downgrade(cfg, "0019")
        with engine.connect() as c:
            after = {t: [str(x) for x in inspect(c).get_columns(t)] for t in inspect(c).get_table_names()}
            assert c.execute(sql_text('SELECT id, subject FROM "user" ORDER BY id')).all() == [(7, "s7"), (8, "s8")]
        assert after == before  # the column is gone, and nothing else moved
        engine.dispose()
        command.upgrade(cfg, "0020")
        with engine.connect() as c:
            assert c.execute(sql_text('SELECT id, delete_in_chat FROM "user" ORDER BY id')).all() == [(7, 0), (8, 0)]
    finally:
        engine.dispose()


def test_0020_follows_0019():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(alembic_config("sqlite://"))
    assert script.get_revision("0020").down_revision == "0019"


@pytest.mark.parametrize("value, stored_as", [(True, True), (False, False), ("chat", True), ("page", False)])
def test_the_setter_takes_a_bool_or_the_forms_two_words(make_user, value, stored_as):
    user = make_user()
    done = services.set_delete_in_chat(user.id, value)
    assert done == {"delete_in_chat": stored_as, "changed": stored_as}
    assert services.set_delete_in_chat(user.id, value) == {"delete_in_chat": stored_as, "changed": False}


@pytest.mark.parametrize("value", ["on", "", "true", None, 1, "Chat"])
def test_the_setter_refuses_anything_else_and_changes_nothing(make_user, value):
    user = make_user()
    refused = services.set_delete_in_chat(user.id, value)
    assert refused["error"] == "invalid_field" and refused["fix"] == "Use one of: chat, page."
    with db.session_scope() as s:
        assert s.get(User, user.id).delete_in_chat is False


def test_the_setter_is_not_a_counted_write():
    assert "set_delete_in_chat" not in common.WRITE_FUNCTIONS


def test_update_settings_never_sets_it(writer):
    http, token, account = writer
    refused = services.update_settings(account, {"delete_in_chat": True}, "claude")
    assert refused["error"] == "not_allowed" and "delete_in_chat" in NEVER_SETTABLE
    assert "cannot be changed here" in refused["message"]
    result = failed(http, token, "update_settings", {"delete_in_chat": True})
    assert result["error"]
    with db.session_scope() as s:
        assert s.get(User, account).delete_in_chat is False


# ---------------------------------------------------------------- link mode: the preview, and every confirm refused

@pytest.mark.parametrize("kind", KINDS)
def test_in_link_mode_the_first_call_is_a_preview_with_the_page_and_no_code(writer, kind):
    http, token, account = writer
    entry_id = make(account, kind)
    before = stored(kind, entry_id)
    first = preview(http, token, kind, entry_id)
    assert stored(kind, entry_id) == before
    assert list(first) == ["kind", "id", "deleted", "dry_run", "entry", "note", "links", *ends(kind)]
    assert (first["kind"], first["id"], first["deleted"], first["dry_run"], first["note"]) == (
        kind, entry_id, False, True, LINK_NOTE)
    assert "confirm" not in first
    assert first["links"] == {"delete": links.delete_page(kind, entry_id)}
    assert path_of(first["links"]["delete"]) == f"/entries/{kind}/{entry_id}/delete"
    assert first["entry"] == told(services.get_entry(account, kind, entry_id)["entry"])  # as an assistant is given it
    assert first["revision"] == 1  # a preview is no change
    DeleteEntryResult.model_validate({k: v for k, v in first.items() if k != "revision"})


@pytest.mark.parametrize("kind", KINDS)
def test_in_link_mode_a_confirm_deletes_nothing_even_the_right_code(writer, kind):
    http, token, account = writer
    entry_id = make(account, kind)
    with db.session_scope() as s:
        right = entries.confirm_code(account, kind, s.get(entries._deletable()[kind], entry_id))
    before = stored(kind, entry_id)
    for sent in (right, "000000000000", ""):
        refused = failed(http, token, "delete_entry", {**named(kind, entry_id), "confirm": sent})
        assert refused == {"error": "confirm_on_page",
                           "message": "This account confirms each delete on a Spotter page, so nothing was deleted.",
                           "fix": ON_PAGE_FIX, "links": {"delete": links.delete_page(kind, entry_id)}}, sent
        assert stored(kind, entry_id) == before and live(kind, entry_id)


def test_in_link_mode_the_refusal_is_logged_as_a_refused_call(writer):
    http, token, account = writer
    entry_id = make(account, "bodyweight")
    failed(http, token, "delete_entry", {**named("bodyweight", entry_id), "confirm": "x"})
    with db.session_scope() as s:
        last = s.scalars(select(CallLog).where(CallLog.function == "delete_entry").order_by(CallLog.id.desc())).first()
        assert (last.ok, last.error_code) == (False, "confirm_on_page")


def test_in_link_mode_the_web_and_a_direct_call_still_delete_at_once(writer):
    _, _, account = writer
    entry_id = make(account, "bodyweight")
    done = services.delete_entry(account, "bodyweight", entry_id)
    assert done["deleted"] is True and "dry_run" not in done and not live("bodyweight", entry_id)


def test_the_not_allowed_switch_still_comes_first(writer):
    http, token, account = writer
    entry_id = make(account, "bodyweight")
    set_switch(account, "log")
    refused = failed(http, token, "delete_entry", named("bodyweight", entry_id))
    assert refused["error"] == "not_allowed" and live("bodyweight", entry_id)


def test_a_choice_moved_to_the_page_while_a_code_was_held_refuses_the_code(writer):
    http, token, account = writer
    in_chat(account)
    entry_id = make(account, "bodyweight")
    code = preview(http, token, "bodyweight", entry_id)["confirm"]
    in_chat(account, False)
    refused = failed(http, token, "delete_entry", {**named("bodyweight", entry_id), "confirm": code})
    assert refused["error"] == "confirm_on_page" and live("bodyweight", entry_id)


def test_another_persons_entry_is_not_found_in_link_mode(writer, make_user):
    http, token, _ = writer
    other = make_user()
    theirs = services.log_bodyweight(other.id, {"kg": 70}, "web")["id"]
    refused = failed(http, token, "delete_entry", named("bodyweight", theirs))
    assert refused["error"] == "not_found" and "links" not in refused


# ---------------------------------------------------------------- chat mode: the two calls as they were

@pytest.mark.parametrize("kind", KINDS)
def test_in_chat_mode_the_two_calls_stand_as_they_were(writer, kind):
    http, token, account = writer
    in_chat(account)
    entry_id = make(account, kind)
    first = preview(http, token, kind, entry_id)
    assert list(first) == ["kind", "id", "deleted", "dry_run", "entry", "confirm", "note", *ends(kind)]
    assert first["note"] == PREVIEW_NOTE and "links" not in first and live(kind, entry_id)
    second = preview(http, token, kind, entry_id, confirm=first["confirm"])
    assert (second["deleted"], second["dry_run"]) == (True, False) and not live(kind, entry_id)


# ---------------------------------------------------------------- the words a model reads

def test_one_rule_for_both_modes_in_the_instructions_and_the_description(make_client):
    assert mcp_server.DELETE_RULE == RULE
    assert "Deleting: " + RULE + " " in agent_text.INSTRUCTIONS and len(agent_text.INSTRUCTIONS) < 4096  # as served
    from .test_mcp import registered_tools

    tool = registered_tools(make_client())["delete_entry"]
    assert RULE in tool["description"] and "links.delete" in tool["description"]
    assert "in two calls" not in tool["description"]
    out = tool["outputSchema"]
    assert "links" in out["properties"] and "links" not in out.get("required", [])


def test_the_new_words_keep_the_text_rules():
    from . import text_rules as tr

    for words in (RULE, LINK_NOTE, ON_PAGE_FIX, entries.ON_PAGE[1], WARNING, web.DELETE_PAGE_NOTE,
                  *(line for _, _, line in web.DELETE_CONFIRM_CHOICES)):
        assert tr.check(words, tr.CLAUDE) == [], words
        assert "—" not in words


@pytest.mark.parametrize("kind, entry_id", [("bodyweight", 12), ("saved_food", 3), ("lift_session", 1)])
def test_the_link_builds_from_the_site_address(kind, entry_id):
    assert links.delete_page(kind, entry_id) == SITE + f"/entries/{kind}/{entry_id}/delete"


@pytest.mark.parametrize("kind, entry_id", [("Bodyweight", 1), ("../x", 1), ("bodyweight", 0), ("bodyweight", "1"),
                                            ("bodyweight", True), ("", 1)])
def test_the_link_refuses_anything_but_a_kind_word_and_an_id(kind, entry_id):
    with pytest.raises(ValueError):
        links.delete_page(kind, entry_id)


# ---------------------------------------------------------------- the page

def made_on_web(kind: str) -> int:
    """One entry of this kind for the person signed in on the web client."""
    return make(only_user().id, kind)


def test_the_page_signs_a_signed_out_visitor_in_first(client):
    r = client.get("/entries/bodyweight/1/delete")
    assert r.status_code == 303 and r.headers["location"] == SITE + "/sign-in?view=%2Fentries%2Fbodyweight%2F1%2Fdelete"


@pytest.mark.parametrize("kind", KINDS)
def test_the_page_shows_the_entry_and_a_delete_that_posts_to_its_kinds_own_delete(client, kind):
    sign_in(client)
    entry_id = made_on_web(kind)
    before = stored(kind, entry_id)
    for method in (client.get, client.head):
        r = method(f"/entries/{kind}/{entry_id}/delete")
        assert r.status_code == 200
    assert stored(kind, entry_id) == before  # a GET or a HEAD never deletes
    page = client.get(f"/entries/{kind}/{entry_id}/delete").text
    name = web.DELETE_PAGE_KINDS[kind][0]
    assert f"<h1>Delete this {name}?</h1>" in page
    [form] = re.findall(r"<form method=\"post\" action=\"([^\"]+)\">", page.split("<main")[1])
    assert form == action_of(kind, entry_id)
    assert 'name="csrf_token"' in page and 'name="key"' in page and web.DELETE_PAGE_NOTE in page


def test_the_page_says_each_kind_in_one_line(client):
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.update_settings(uid, {"time_zone": "UTC"}, "web")
    today = users.today_for(only_user())
    day = formatting.day(today, today)
    weigh = services.log_bodyweight(uid, {"kg": 80}, "claude")["id"]
    waist = services.log_measurement(uid, {"kind": "waist", "value": 84}, "claude")["id"]
    dal = services.log_food(uid, {"entries": [{"description": "Dal", "kcal": 180, "meal": "lunch"}]}, "claude")["ids"][0]
    roti = services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")["id"]
    for kind, entry_id, line in (("bodyweight", weigh, f"Weigh-in 80 kg on {day}."),
                                 ("measurement", waist, f"Waist 84 cm on {day}."),
                                 ("food_entry", dal, f"Dal, 180 kcal, lunch, on {day}."),
                                 ("saved_food", roti, "Roti, 1 roti: 120 kcal.")):
        page = client.get(f"/entries/{kind}/{entry_id}/delete").text
        assert f'<h2 id="line-title">{line}</h2>' in page, (kind, page.split("<main")[1][:600])


def test_a_session_and_a_cardio_entry_list_their_parts_and_no_sentence_runs_past_25_words(client):
    """A session's one line runs past a page's 25 words a sentence at three lifts, a cardio entry's at its every part:
    the page says the head, then one line a lift or one a part, in entry_words' own words."""
    from . import text_rules as tr
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.update_settings(uid, {"time_zone": "UTC"}, "web")
    today = users.today_for(only_user())
    yesterday = (today - timedelta(days=1)).isoformat()
    assert "error" not in services.log_bodyweight(uid, {"kg": 80}, "claude")
    session = services.log_lifts(uid, {"sets": [
        *[{"exercise": "Back Squat", "weight_kg": 80, "reps": 5}] * 3,
        *[{"exercise": "Bench Press", "weight_kg": 60, "reps": 5}] * 3,
        *[{"exercise": "Barbell Row", "weight_kg": 50, "reps": 8}] * 3]}, "claude")["id"]
    run = services.log_cardio(uid, {"exercise": "Outdoor Run", "minutes": 90, "distance_km": 12.5, "date": yesterday,
                                    "machine_kcal": 1000}, "claude")
    assert "error" not in run, run
    day, before = formatting.day(today, today), formatting.day(today - timedelta(days=1), today)
    for kind, entry_id, head, items in (
            ("lift_session", session, f"Lift session on {day}.",
             ["Back Squat 3 × 5 at 80 kg", "Bench Press 3 × 5 at 60 kg", "Barbell Row 3 × 8 at 50 kg"]),
            ("cardio_entry", run["id"], f"Outdoor Run on {before} for 1:30:00.", None)):
        main = client.get(f"/entries/{kind}/{entry_id}/delete").text.split("<main")[1].split("</main>")[0]
        assert f'<h2 id="line-title">{head}</h2>' in main, main[:800]
        listed = re.findall(r"<li>([^<]*)</li>", main)
        summary = services.delete_entry(uid, kind, entry_id, "claude", may_delete=lambda can: None)["summary"]
        if items is not None:
            assert listed == items
        else:  # the cardio entry: distance and pace, the estimate from body weight now, the machine's figure
            assert len(listed) == 3 and listed[1].startswith("About ") and listed[2].startswith("The machine said ")
        joined = head[:-1] + (": " + " and ".join([", ".join(listed[:-1]), listed[-1]]) if kind == "lift_session"
                              else ", " + ", ".join(x[:1].lower() + x[1:] for x in listed)) + "."
        assert joined == summary  # the page's words are the preview's, split
        assert len(re.findall(r"\S*[A-Za-z0-9]\S*", summary)) > tr.SENTENCE_WORDS  # as one line it ran too long
        texts = [head, *listed]
        assert all(tr.check_sentence_length(text) == [] for text in texts), texts


@pytest.mark.parametrize("address", ["/entries/goal/1/delete", "/entries/lifts/1/delete", "/entries/bodyweight/01/delete",
                                     "/entries/bodyweight/abc/delete", "/entries/bodyweight/99999/delete"])
def test_the_page_answers_the_one_404_for_anything_not_the_persons_own_live_entry(client, address):
    sign_in(client)
    r = client.get(address)
    assert r.status_code == 404 and "Page not found" in r.text


def test_another_persons_entry_and_a_deleted_one_are_the_one_404(client, make_user):
    sign_in(client)
    me = only_user().id
    mine = make(me, "bodyweight")
    services.delete_entry(me, "bodyweight", mine)
    other = make_user()
    theirs = services.log_bodyweight(other.id, {"kg": 70}, "web")["id"]
    for entry_id in (theirs, mine):
        r = client.get(f"/entries/bodyweight/{entry_id}/delete")
        assert r.status_code == 404 and "Page not found" in r.text and "70" not in main_of(r.text).text()


def test_the_link_from_a_preview_opens_the_page_and_delete_then_undo_work(client):
    sign_in(client)
    uid = only_user().id
    entry_id = made_on_web("bodyweight")
    answer = services.delete_entry(uid, "bodyweight", entry_id, "claude", may_delete=lambda can: None)
    address = path_of(answer["links"]["delete"])
    assert client.get(address).status_code == 200 and live("bodyweight", entry_id)
    landed = location(post(client, address, revision=str(revision_of("bodyweight", entry_id))))
    assert not live("bodyweight", entry_id)
    day = client.get(landed).text
    assert "Weigh-in deleted." in day and f'action="/entries/bodyweight/{entry_id}/restore"' in day
    back = location(post(client, f"/entries/bodyweight/{entry_id}/restore",
                         revision=str(revision_of("bodyweight", entry_id))))
    assert live("bodyweight", entry_id) and "Weigh-in restored." in client.get(back).text


@pytest.mark.parametrize("kind, lands", [("saved_food", "/foods"), ("routine", "/routines"), ("program", "/routines")])
def test_delete_from_the_page_lands_on_foods_or_routines_with_undo(client, kind, lands):
    sign_in(client)
    entry_id = made_on_web(kind)
    landed = location(post(client, action_of(kind, entry_id), revision=str(revision_of(kind, entry_id))))
    assert path_of(landed) == lands and f"deleted={kind}:{entry_id}" in landed and not live(kind, entry_id)
    assert "Undo" in client.get(landed).text


def test_the_delete_without_the_form_token_is_refused_and_deletes_nothing(client):
    sign_in(client)
    entry_id = made_on_web("bodyweight")
    r = client.post(f"/entries/bodyweight/{entry_id}/delete", data={})
    assert r.status_code == 403 and live("bodyweight", entry_id)


# ---------------------------------------------------------------- Settings

def assistant_panel(page: str):
    return signed_in.panel(page, "Your AI")


def confirms(page: str):
    """(what the row says is chosen, the value checked in its form)."""
    panel = assistant_panel(page)
    [checked] = [i.attrs["value"] for i in signed_in.row(panel, "Confirm a delete").find_all("input")
                 if i.attrs.get("name") == "delete_in_chat" and "checked" in i.attrs]
    return signed_in.rows(panel)["Confirm a delete"], checked


def test_settings_shows_the_choice_beside_the_switch_with_its_warning(client):
    sign_in(client)
    page = client.get("/settings").text
    panel = assistant_panel(page)
    row = signed_in.row(panel, "Confirm a delete")
    assert list(signed_in.rows(panel))[:2] == ["Allowed to", "Confirm a delete"]  # the switch stays
    assert [f.attrs["action"] for f in signed_in.row(panel, "Allowed to").find_all("form")] == ["/settings/claude-can#assistant"]
    assert [f.attrs["action"] for f in row.find_all("form")] == ["/settings/delete-confirm#assistant"]
    assert [signed_in.text(one) for one in row.find_all("legend")] == ["Where you confirm a delete"]
    assert confirms(page) == ("On a Spotter page", "page")
    [warning] = [p for p in row.find_all("p") if p.attrs.get("id") == "delete-confirm-warning"]
    assert signed_in.text(warning) == WARNING
    assert {i.attrs["value"]: i.attrs.get("aria-describedby") for i in row.find_all("input")
            if i.attrs.get("name") == "delete_in_chat"} == {"page": None, "chat": "delete-confirm-warning"}


def test_settings_saves_the_chat_and_the_page_back_on_the_card(client):
    sign_in(client)
    landed = location(post(client, "/settings/delete-confirm", delete_in_chat="chat"))
    assert landed == SITE + "/settings?saved=delete_in_chat#assistant"
    assert only_user().delete_in_chat is True
    page = client.get(landed).text
    assert "Saved. This is where you confirm a delete." in signed_in.text(assistant_panel(page))
    assert confirms(page) == ("In the chat", "chat")
    again = location(post(client, "/settings/delete-confirm", delete_in_chat="chat"))
    assert "saved=unchanged" in again
    location(post(client, "/settings/delete-confirm", delete_in_chat="page"))
    assert only_user().delete_in_chat is False


@pytest.mark.parametrize("sent", [{"delete_in_chat": "yes"}, {}])
def test_settings_refuses_any_other_value_in_its_own_words(client, sent):
    sign_in(client)
    r = post(client, "/settings/delete-confirm", **sent)
    assert r.status_code == 400 and web.DELETE_CONFIRM_ERROR in signed_in.text(assistant_panel(r.text))
    assert only_user().delete_in_chat is False


def test_settings_choice_needs_the_form_token_and_a_sign_in(client):
    r = client.post("/settings/delete-confirm", data={"delete_in_chat": "chat"})
    assert r.status_code in (303, 403)
    sign_in(client)
    r = client.post("/settings/delete-confirm", data={"delete_in_chat": "chat"})
    assert r.status_code == 403 and only_user().delete_in_chat is False
    r = client.get("/settings/delete-confirm")
    assert location(r) == SITE + "/settings#assistant"


def test_settings_choice_is_never_refused_by_the_write_limit(client, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(common, "WRITE_LIMIT", 0)
    location(post(client, "/settings/delete-confirm", delete_in_chat="chat"))
    assert only_user().delete_in_chat is True
    assert session_of(client)


def test_the_export_carries_where_a_delete_is_confirmed(client):
    sign_in(client)
    uid = only_user().id
    for word, held in (("page", "false"), ("chat", "true")):
        assert "error" not in services.set_delete_in_chat(uid, word)
        rows = services.export_data(uid)["files"]["account.csv"].lstrip("﻿").splitlines()
        header, row = rows[0].split(","), rows[1].split(",")
        assert header[header.index("claude_can") + 1] == "delete_in_chat"
        assert row[header.index("delete_in_chat")] == held
