import hashlib
import json
from contextlib import nullcontext
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import delete, func, or_, select, update

from app import db, rules
from app.context_models import ContextPermission, ContextReceipt, ContextRecord, ContextVersion
from app.models import User
from app.services import consent
from app.services.common import lock_user


class ContextError(ValueError):
    pass


KINDS = frozenset(("aim", "priority", "body", "constraint", "food", "training", "life", "coverage", "device",
                   "source", "intent", "intention", "preference", "goal", "schedule"))


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def _time(value):
    if value is None or value == "":
        return None
    try:
        parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
        if not isinstance(parsed, datetime) or parsed.utcoffset() is None:
            raise ValueError
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise ContextError("invalid_expiry") from None


def _value(value, limit, *, optional=False):
    if optional and value in ("", None):
        return None
    # rules.text: stripped, at most `limit` characters, and no control character but a newline or a tab (the
    # database cannot store some of them).
    kept, err = rules.text(value, "text", limit) if isinstance(value, str) else (None, True)
    if err or not rules.visible(kept):  # nothing, or only characters nobody can see
        raise ContextError("invalid_context")
    return kept


def _payload(kind, scope, text, source_domain, expires_at):
    if not isinstance(kind, str) or kind not in KINDS:
        raise ContextError("invalid_kind")
    expires_at = _time(expires_at)
    return dict(kind=kind, scope=_value(scope, 160, optional=True), text=_value(text, 1024),
                source_domain=_value(source_domain, 80, optional=True),
                expires_at=expires_at.isoformat() if expires_at else None)


def _view(row):
    return dict(id=row.id, revision=row.revision, kind=row.kind, scope=row.scope, text=row.text,
                source_domain=row.source_domain,
                expires_at=row.expires_at.isoformat() if row.expires_at else None,
                confirmed_at=row.confirmed_at.isoformat() if row.confirmed_at else None)


def _locked(s, user_id):
    user = lock_user(s, user_id)
    if user is None or user.status != "active" or user.delete_started_at is not None:
        raise ContextError("not_allowed")


def _permissions(s, user_id):
    row = s.get(ContextPermission, user_id)
    return dict(retain=bool(row and row.retain), share=bool(row and row.retain and row.share))


def permissions(user_id):
    with db.new_session() as s:
        return _permissions(s, user_id)


def set_permissions(user_id, *, retain, share, key=None):
    """key: the form's write key. A key already used changes nothing: a page sent again later cannot turn keeping
    off a second time and erase the notes saved since."""
    if type(retain) is not bool or type(share) is not bool or (share and not retain):
        raise ContextError("invalid_permission")
    with db.session_scope() as s:
        _locked(s, user_id)
        if key is not None:
            if s.get(ContextReceipt, (user_id, "permission", _hash(key))) is not None:
                return
            s.add(ContextReceipt(user_id=user_id, operation="permission", key_hash=_hash(key), fingerprint=None,
                                 record_id="", revision=0))
            s.flush()
        if retain and not consent.can_log(user_id, s):
            raise ContextError("not_allowed")
        if share and not consent.can_share(user_id, s):
            raise ContextError("not_allowed")
        if not retain:
            purge(s, user_id)
        s.merge(ContextPermission(user_id=user_id, retain=retain, share=share))
        return dict(retain=retain, share=share)


def _records(s, user_id, limit=None):
    stmt = select(ContextRecord).where(ContextRecord.user_id == user_id, ContextRecord.text.is_not(None))
    stmt = stmt.order_by(ContextRecord.id)
    return s.scalars(stmt.limit(limit) if limit is not None else stmt)


def list_records(user_id):
    with db.new_session() as s:
        if not _permissions(s, user_id)["retain"] or not consent.can_log(user_id, s):
            return []
        return [_view(row) for row in _records(s, user_id)]


def records_for_read(user_id, exercise=None, *, session=None):
    with (db.new_session() if session is None else nullcontext(session)) as s:
        user = s.get(User, user_id)
        if user is None or user.status != "active" or user.delete_started_at is not None:
            raise ContextError("not_allowed")
        if not _permissions(s, user_id)["share"] or not consent.can_share(user_id, s):
            return ()
        scope = exercise.lower().strip() if exercise else ""
        now = db.utcnow()
        rows = s.scalars(select(ContextRecord).where(
            ContextRecord.user_id == user_id, ContextRecord.text.is_not(None),
            or_(ContextRecord.scope.is_(None), ContextRecord.scope == "*", func.lower(ContextRecord.scope) == scope),
            or_(ContextRecord.expires_at.is_(None), ContextRecord.expires_at > now),
        ).order_by(ContextRecord.id).limit(16))
        return tuple(_view(row) for row in rows)


def _mutate(user_id, operation, record_id, key, expected_revision, confirmed, payload=None, restore_revision=None):
    if confirmed is not True:
        raise ContextError("confirmation_required")
    if type(expected_revision) is not int or expected_revision < 0:
        raise ContextError('invalid_revision')
    key_hash = _hash(_value(key, 128))
    fingerprint = _hash([record_id, expected_revision, payload, restore_revision])
    with db.session_scope() as s:
        _locked(s, user_id)
        if not _permissions(s, user_id)["retain"] or not consent.can_log(user_id, s):
            raise ContextError("not_allowed")
        receipt = s.get(ContextReceipt, (user_id, operation, key_hash))
        if receipt:
            if receipt.fingerprint is None:
                raise ContextError("erased")
            if receipt.fingerprint != fingerprint:
                raise ContextError("key_reused")
            return dict(id=receipt.record_id, revision=receipt.revision)
        row = s.get(ContextRecord, (user_id, record_id)) if record_id else None
        if operation == "create":
            row = ContextRecord(user_id=user_id, id=uuid4().hex, revision=0)
            s.add(row)
        elif row is None or row.text is None or row.revision != expected_revision:
            raise ContextError("revision_conflict")
        if row.revision >= 2**31 - 1:
            raise ContextError("revision_conflict")
        row.revision += 1
        if operation == "erase":
            s.execute(delete(ContextVersion).where(ContextVersion.user_id == user_id,
                                                   ContextVersion.record_id == row.id))
            s.execute(update(ContextReceipt).where(ContextReceipt.user_id == user_id,
                                                   ContextReceipt.record_id == row.id).values(fingerprint=None))
            for field in ("kind", "scope", "text", "source_domain", "expires_at", "confirmed_at"):
                setattr(row, field, None)
        else:
            if operation == "restore":
                version = s.get(ContextVersion, (user_id, row.id, restore_revision))
                if version is None:
                    raise ContextError("revision_not_found")
                payload = version.payload
            payload = dict(payload, confirmed_at=db.utcnow().isoformat())
            for field, value in payload.items():
                setattr(row, field, _time(value) if field in ("expires_at", "confirmed_at") else value)
            s.add(ContextVersion(user_id=user_id, record_id=row.id, revision=row.revision, payload=payload))
        s.add(ContextReceipt(user_id=user_id, operation=operation, key_hash=key_hash, fingerprint=fingerprint,
                             record_id=row.id, revision=row.revision))
        return dict(id=row.id, revision=row.revision)


def create(user_id, *, key, kind, scope, text, source_domain=None, expires_at=None, confirmed=False):
    return _mutate(user_id, "create", None, key, 0, confirmed, _payload(kind, scope, text, source_domain, expires_at))


def edit(user_id, record_id, *, key, expected_revision, kind, scope, text, source_domain=None, expires_at=None,
         confirmed=False):
    return _mutate(user_id, "edit", record_id, key, expected_revision, confirmed,
                   _payload(kind, scope, text, source_domain, expires_at))


def restore(user_id, record_id, *, key, expected_revision, restore_revision, confirmed=False):
    if type(restore_revision) is not int or not 0 < restore_revision < 2**31:
        raise ContextError("invalid_revision")
    return _mutate(user_id, "restore", record_id, key, expected_revision, confirmed, restore_revision=restore_revision)


def erase(user_id, record_id, *, key, expected_revision, confirmed=False):
    return _mutate(user_id, "erase", record_id, key, expected_revision, confirmed)


def purge(s, user_id):
    for model in (ContextVersion, ContextRecord, ContextPermission):
        s.execute(delete(model).where(model.user_id == user_id))
    s.execute(update(ContextReceipt).where(ContextReceipt.user_id == user_id).values(fingerprint=None))


def export(s, user_id):
    return dict(permissions=_permissions(s, user_id), records=[_view(row) for row in _records(s, user_id)],
                versions=[dict(id=row.record_id, revision=row.revision, **row.payload)
                          for row in s.scalars(select(ContextVersion).where(ContextVersion.user_id == user_id)
                                               .order_by(ContextVersion.record_id, ContextVersion.revision))])
