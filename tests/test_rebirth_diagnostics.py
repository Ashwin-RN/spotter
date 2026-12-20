"""Minimal diagnostics (Stage 8, package B): with SPOTTER_DIAGNOSTICS on and every store switched, a call's row
carries only allowlisted labels in its notes: guide=<8 hex of the guide's version>, ctx=asked, q=<queries batched> and
cursor=first|next. Never a note's text, id or count, nor whether any note went out. Off by default, and off with five
stores switched. Synthetic data only; no network."""

import contextvars
import re

import pytest
from sqlalchemy import select

from app import calllog, config, db, services
from app.models import CallLog
from tests.conftest import claims, sign
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import SHOULDER, _use, choose, ok, save, switched  # noqa: F401 - fixtures
from tests.test_rebirth_plans import WRITERS as PLAN_WRITERS, _migrated, _switch
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

LABEL = re.compile(r"^(guide=[0-9a-f]{8}|ctx=asked|q=[1-5]|cursor=(first|next))$")


def last_notes() -> str:
    with db.session_scope() as s:
        return s.scalars(select(CallLog.notes).order_by(CallLog.id.desc()).limit(1)).first() or ""


def labels(notes: str) -> list[str]:
    return [part for part in notes.split() if part.split("=", 1)[0] in calllog.LABELS]


def signed_in(web_client, options, **extra):
    client = web_client(**options, **extra)
    sign_in(client)
    user = only_user()
    assert "error" not in services.update_settings(user.id, {"time_zone": "UTC"}, "web")
    return client, sign(claims(sub=user.subject), seed=False), user.id


def test_with_the_setting_on_each_label_is_written_and_nothing_else(switched, web_client):
    options, _ = switched
    client, token, uid = signed_in(web_client, options, diagnostic_labels=True)
    choose(uid, True, True)
    for i in range(40):
        ok(save(uid, f"{i:02d} {SHOULDER} " + "x" * 900))
    guide = call(client, token, "guide", topic="plateau")
    assert labels(last_notes()) == [f"guide={guide['note'][len('sha256:'):][:8]}"]
    asked = call(client, token, "get_trends", context=True)
    assert asked["context"] and labels(last_notes()) == ["ctx=asked"]
    call(client, token, "get_trends")
    assert labels(last_notes()) == []
    call(client, token, "get_data", queries=[{"area": "food"}, {"area": "context"}, {"area": "bodyweight"}])
    assert labels(last_notes()) == ["q=3", "cursor=first"]
    page = call(client, token, "get_data", area="context")
    assert labels(last_notes()) == ["cursor=first"]
    call(client, token, "get_data", area="context", cursor=page["cursor"])
    assert labels(last_notes()) == ["cursor=next"]
    first = call(client, token, "get_log", days=7)
    assert labels(last_notes()) == ["cursor=first"]
    call(client, token, "get_log", days=7, before=first["before"])
    assert labels(last_notes()) == ["cursor=next"]
    with db.session_scope() as s:
        every = [n or "" for n in s.scalars(select(CallLog.notes))]
    for notes in every:
        assert len(notes) <= calllog.NOTES_MAX
        assert SHOULDER not in notes and "xxxx" not in notes
        assert all(LABEL.match(part) for part in labels(notes)), notes


def test_with_the_setting_off_no_label_is_written(switched, web_client):
    options, _ = switched
    client, token, uid = signed_in(web_client, options)
    choose(uid, True, True)
    ok(save(uid))
    call(client, token, "guide", topic="plateau")
    call(client, token, "get_trends", context=True)
    call(client, token, "get_data", queries=[{"area": "food"}, {"area": "context"}])
    call(client, token, "get_log", days=7)
    with db.session_scope() as s:
        assert not [n for n in s.scalars(select(CallLog.notes)) if n and labels(n)]


def test_with_five_stores_switched_the_setting_writes_no_label(tmp_path, monkeypatch, web_client):
    previous = config.get_settings()
    url = _migrated(tmp_path, "five-labels.db")
    _switch(url)
    try:
        options, _ = _use(url, monkeypatch, PLAN_WRITERS)
        client, token, _ = signed_in(web_client, options, diagnostic_labels=True)
        call(client, token, "get_log", days=7)
        call(client, token, "get_data", area="food")
        with db.session_scope() as s:
            assert not [n for n in s.scalars(select(CallLog.notes)) if n and labels(n)]
    finally:
        db.dispose()
        config.use_settings(previous)


@pytest.mark.parametrize("key, word", [("guide", "ABCDEF12"), ("guide", "abc"), ("ctx", "sent"),
                                       ("ctx", "withheld"), ("q", "6"), ("q", "0"), ("cursor", "last"),
                                       ("note", "asked"), ("ctx", SHOULDER)])
def test_a_label_outside_the_allowlist_is_never_written(key, word):
    def run():
        held = calllog.new_notes()
        calllog.label(key, word)
        return held
    assert contextvars.copy_context().run(run) == {}


def test_a_label_that_would_not_fit_whole_is_left_out():
    def run():
        held = calllog.new_notes()
        calllog.note("kind", "y" * (calllog.NOTES_MAX - len("kind=") - 4))
        calllog.label("ctx", "asked")
        return held
    assert "ctx" not in contextvars.copy_context().run(run)


def test_the_setting_is_off_by_default_and_read_from_the_environment():
    assert config.Settings.__dataclass_fields__["diagnostic_labels"].default is False
    assert config.load_settings({}).diagnostic_labels is False
    assert config.load_settings({"SPOTTER_DIAGNOSTICS": "0"}).diagnostic_labels is False
    assert config.load_settings({"SPOTTER_DIAGNOSTICS": "1"}).diagnostic_labels is True
