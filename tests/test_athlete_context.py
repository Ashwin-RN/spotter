from datetime import datetime, timezone

import pytest

from app import db
from app.services import athlete_context as context

pytestmark = pytest.mark.old_side  # the pilot's own tables, which the move retired


def test_consent_scope_expiry_and_owner(make_user, monkeypatch):
    user, other = make_user().id, make_user().id
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2026, 12, 17, tzinfo=timezone.utc))
    assert context.permissions(user) == {"retain": False, "share": False}
    with pytest.raises(context.ContextError, match="not_allowed"):
        context.create(user, key="row", kind="body", scope="Bench Press", text="Shoulder hurts.", confirmed=True)
    context.set_permissions(user, retain=True, share=False)
    for key, scope, expiry in (("row", "Bench Press", None), ("other", "Squat", None),
                               ("expired", "Bench Press", "2025-01-01T00:00:00+00:00")):
        context.create(user, key=key, kind="body", scope=scope, text=key, expires_at=expiry, confirmed=True)
    assert len(context.list_records(user)) == 3
    assert {row['confirmed_at'] for row in context.list_records(user)} == {'2026-12-17T00:00:00+00:00'}
    assert not context.records_for_read(user, "Bench Press")
    context.set_permissions(user, retain=True, share=True)
    assert [row["text"] for row in context.records_for_read(user, "bench press")] == ["row"]
    assert not context.records_for_read(other, "Bench Press")


def test_receipt_revision_restore_erase_and_revocation(make_user, monkeypatch):
    user = make_user().id
    context.set_permissions(user, retain=True, share=True)
    fields = dict(kind="training", scope=None, text="Original.")
    with pytest.raises(context.ContextError, match="confirmation_required"):
        context.create(user, key="create", **fields)
    monkeypatch.setattr(db, 'utcnow', lambda: datetime(2026, 12, 16, tzinfo=timezone.utc))
    original = context.create(user, key="create", confirmed=True, **fields)
    assert context.create(user, key="create", confirmed=True, **fields) == original
    with pytest.raises(context.ContextError, match="key_reused"):
        context.create(user, key="create", confirmed=True, **(fields | {"text": "Another."}))
    target = original["id"]
    monkeypatch.setattr(db, 'utcnow', lambda: datetime(2026, 12, 17, tzinfo=timezone.utc))
    context.edit(user, target, key="edit", expected_revision=1, confirmed=True, **(fields | {"text": "Next."}))
    with pytest.raises(context.ContextError, match="revision_conflict"):
        context.edit(user, target, key="stale", expected_revision=1, confirmed=True, **fields)
    assert context.restore(user, target, key="undo", expected_revision=2, restore_revision=1, confirmed=True) == {
        "id": target, "revision": 3,
    }
    assert context.list_records(user)[0]["text"] == "Original."
    with db.new_session() as s:
        versions = context.export(s, user)["versions"]
    assert [v["confirmed_at"] for v in versions] == [
        "2026-12-16T00:00:00+00:00", "2026-12-17T00:00:00+00:00", "2026-12-17T00:00:00+00:00",
    ]
    context.erase(user, target, key="erase", expected_revision=3, confirmed=True)
    assert context.erase(user, target, key="erase", expected_revision=3, confirmed=True)["revision"] == 4
    with pytest.raises(context.ContextError, match="erased"):
        context.create(user, key="create", confirmed=True, **fields)
    with db.new_session() as s:
        assert not context.export(s, user)["versions"]
    context.set_permissions(user, retain=False, share=False)
    with pytest.raises(context.ContextError, match="not_allowed"):
        context.erase(user, target, key="erase", expected_revision=3, confirmed=True)
    context.set_permissions(user, retain=True, share=True)
    with pytest.raises(context.ContextError, match="erased"):
        context.create(user, key="create", confirmed=True, **fields)
