"""Weight commands and the transaction shared by candidate writes."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
import json
from secrets import token_urlsafe

from sqlalchemy import delete, or_, select, update

from app import db, fitness_store, links, metrics, rules, users
from app.weight_store import Weight, allocate, history, pending, receipts, receipt_key

_history = history
from app.services import common, consent

HOLD = timedelta(minutes=5)
NO_END = datetime(9999, 1, 1, tzinfo=timezone.utc)  # when a question ends that waits until it is answered (services/slips.py)
KIND = "bodyweight"
# What an assistant is told of a weigh-in that waits, folded: one alone, and several in one question (hold_all). It
# names the person: told to "confirm the proposed change", an assistant confirmed it without asking.
HELD = ("Nothing is written yet. Tell the person the weight and its date, and ask if it is right. After their answer, "
        "send log with kind bodyweight, details.action confirm or cancel, and details.proposal as given.")
# The same beside entries of the same call that are written: only the weigh-ins that wait are not.
HELD_BESIDE = HELD.replace("Nothing is written yet. Tell the person the weight",
                           "The weigh-ins that wait are not written yet: the rest is. Tell the person each weight")
# What an answer that asked something beside its results says once the question has ended, however it did.
CLOSED = "The question about the weigh-ins is closed: read the day with get_log."


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class Kept(dict):
    """An answer atomic gave from a receipt: nothing ran for this call. A dict in every other way, so both doors send
    it as they send any answer, and log the call as a repeat."""


def _authority_parts(s, user, include_zone) -> dict:
    values = dict(consent=consent.newest_event(user.id, s), status=user.status, changed=user.status_at,
                  rights=user.claude_can, deletion=user.delete_in_chat, zone=user.time_zone if include_zone else None)
    if fitness_store.active("memory"):  # the two note choices and their revision: a change is a change of authority
        from app.services import memory
        values["notes"] = memory.choice_key(s, user.id)
    return values


def _authority(s, user, *, include_zone=True):
    return common.fingerprint("authority", _authority_parts(s, user, include_zone))


def shared_authority(user_id):
    """What lets an assistant's call through, by name (_authority_parts, the time zone left out), or None when nothing
    does. The MCP door reads it before a call and again before its answer leaves (mcp_server.closed_now)."""
    from app.models import User
    with db.new_session() as s:
        user = s.get(User, user_id)
        if _allowed(s, user, "claude"):
            return _authority_parts(s, user, include_zone=False)


def _allowed(s, user, by):
    return (user is not None and user.status == "active" and user.delete_started_at is None
            and (consent.can_share(user.id, s) if by == "claude" else consent.can_log(user.id, s)))


def _refused():
    return rules.error("consent_required", "This account cannot share or change health data.",
                       "Check access in Settings.")


def closed(answer: dict) -> dict:
    """An answer that has results, without the question it asked: what it wrote, and what undoes it, are still so."""
    return {**{k: v for k, v in answer.items() if k not in ("proposal", "expires_at")}, "note": CLOSED}


def close(s, *where) -> int:
    """End the question of every receipt these rules pick, the one place that does. An answer that has results is kept
    without its question (closed) and is from then on a receipt like any other, with no held_until. Any other answer
    was nothing but the question, so it is emptied. No token is left either way. A receipt that asks nothing is never
    touched, whatever the rules pick. Returns how many it picked."""
    asks = receipts.c.proposal.is_not(None)
    picked = s.execute(select(receipts.c.user_id, receipts.c.key, receipts.c.answer).where(asks, *where)).all()
    for row in picked:
        answer = json.loads(row.answer) if row.answer is not None else {}
        kept = dict(answer=_json(closed(answer)), held_until=None) if "results" in answer else dict(answer=None)
        # asks again: the sweep holds no account's lock, and a consent taken back in between has emptied the answer
        s.execute(update(receipts).where(receipts.c.user_id == row.user_id, receipts.c.key == row.key, asks)
                  .values(proposal=None, **kept))
    return len(picked)


def put_right(s, user_id, token, to) -> None:
    """Each kept answer of this account that asks a question of no end, now answered, as to(answer) makes it: the call
    that asked, sent again, is then told what became of it (slips.answered)."""
    asks = receipts.c.user_id == user_id, receipts.c.answer.contains(token, autoescape=True)
    for row in s.execute(select(receipts.c.key, receipts.c.answer).where(*asks)).all():
        s.execute(update(receipts).where(receipts.c.user_id == user_id, receipts.c.key == row.key)
                  .values(answer=_json(to(json.loads(row.answer)))))


def invalidate(s, user_id):
    close(s, receipts.c.user_id == user_id)  # so a call that wrote something then answers already_done, never "again"
    s.execute(delete(pending).where(pending.c.user_id == user_id, pending.c.expires_at < NO_END))  # one that waits stays
    s.execute(update(receipts).where(receipts.c.user_id == user_id)
              .values(answer=None, fingerprint=None, authority=None, proposal=None))


def atomic(user_id, operation, key, sent, work, *, validate=None, by="claude", lookup_only=False, gate=None,
           asked=False):
    """Validate the public reply and save its exact JSON before committing the mutation. gate(s, user): a refusal or
    None, run under the lock before a bad key, a delete the account does not allow and a kept answer (a note call's
    choices, memory.gate_for), so a note call's refusal is always the same bytes.

    asked: the door has said what this write needs of the account (common.Call.needs) and lock_user has just asked it
    again under the lock, so nothing more is asked here: a page open to a suspended person, or to one with no health
    yes, writes as its own gate says. Left out, the account must be active and its boxes given (_allowed).

    A private note save (memory.private_save: keep on, share off) answers a keyed retry the same whatever text it
    sends: the first answer when it is still kept, already_done when it is not. Another text under a kept key is
    saved as a new note, with no answer kept for it, and answers what the first did.

    An answer given from a receipt comes back as Kept."""
    bad_key = key is not None and not common.is_key(key)
    if bad_key and gate is None:
        return common.invalid_key()
    with db.session_scope() as s:
        user = common.lock_user(s, user_id)
        if asked and user is None:
            return common.no_account()
        if not asked and not _allowed(s, user, by):
            return _refused()
        refused = gate(s, user) if gate is not None else None
        if refused is not None:
            return refused
        if bad_key:
            return common.invalid_key()
        if key is not None:
            key = receipt_key(key)
        if by == "claude" and operation == "delete_entry" and user.claude_can != "log_delete":
            return rules.error("not_allowed", "Deletion is disabled.", "Check Settings.")
        now = db.utcnow()
        authority = _authority(s, user)
        fingerprint = common.fingerprint(operation, {"by": by, "arguments": common.fingerprint(operation, sent)})
        if key is not None:
            held = s.execute(select(receipts).where(receipts.c.user_id == user_id, receipts.c.key == key,
                                                     receipts.c.expires_at > now)).first()
            private = False
            if held and gate is not None and operation == "log" and by == "claude":
                from app.services import memory
                # Only a kept private save's own receipt: any other key's (a routine's, a held weigh-in's, one
                # scrubbed) meets the ordinary checks below, which say nothing of a note.
                private = held.answer == _json(memory.saved_privately()) and memory.private_save(s, user_id)
            if private:  # never an answer that tells one text from another
                if held.authority != authority:
                    return common.already_done(operation)
                if lookup_only:  # over the write limit: the limit's own refusal whatever the text, never a
                    return None  # "Saved" that tells a matching text, or one for a note not written
                if held.fingerprint == fingerprint:
                    return Kept(memory.saved_privately())  # the same save sent again: its first answer
                key = None  # another note under a kept key: saved as new, the key's first answer stands
            elif held:
                if held.operation != operation or held.fingerprint not in (None, fingerprint):
                    return common.key_reused()
                result = json.loads(held.answer) if held.answer is not None else {}
                wrote = "results" in result  # it asked beside what it wrote: a question that ended ends nothing else
                if held.held_until is not None and not wrote and (
                        held.authority != authority or held.held_until <= now or held.proposal is None):
                    return _expired()
                if held.authority != authority or held.answer is None:
                    return common.already_done(operation)
                if result.get("proposal") and not s.scalar(select(pending.c.token).where(
                        pending.c.user_id == user_id, pending.c.token == result["proposal"], pending.c.expires_at > now)):
                    return Kept(closed(result)) if wrote else _expired()
                return Kept(result)
        if lookup_only:
            return None
        s.execute(delete(receipts).where(receipts.c.user_id == user_id, receipts.c.expires_at <= now))
        s.execute(delete(pending).where(pending.c.user_id == user_id, pending.c.expires_at <= now))
        close(s, receipts.c.user_id == user_id, receipts.c.held_until <= now)
        s.info["locked_account"] = user
        scope = db.transaction.set(s)
        try:
            result = work()
            if "error" not in result and "errors" not in result and validate:
                validate(result)
            text = _json({k: v for k, v in result.items() if k != "ask"})  # asks.py's question is the first answer's alone
            size = len(text.encode("utf-8"))
            held = "proposal" in result and (result.get("error") == "ask_first" or "results" in result)
            done = "held" in result or not ("error" in result or "errors" in result or result.get("dry_run"))
            if key is not None and (done or held):
                s.execute(receipts.insert().values(user_id=user_id, key=key, operation=operation,
                    authority=_authority(s, user), fingerprint=fingerprint,
                    proposal=result["proposal"] if held else None,
                    held_until=datetime.fromisoformat(result["expires_at"]) if held else None,
                    answer=text if size <= common.ANSWER_MAX else None,
                    expires_at=now + timedelta(hours=common.KEY_HOURS)))
            return result
        finally:
            db.transaction.reset(scope)
            s.info.pop("locked_account", None)


def daily(points):
    totals = {}
    for d, kg in points:
        totals.setdefault(d, []).append(Decimal(str(kg)))
    return [(d, float(sum(v) / len(v))) for d, v in totals.items()]


def _folds(today) -> bool:
    """Whether a reading dated after today counts as today's: every store switched (body.series)."""
    from app import import_store
    return today is not None and import_store.folded()


def through(end, today) -> date:
    """The last date to read for the days up to end. One that reaches today takes every later date with it: those
    readings are today's in every average (_folds)."""
    return date.max if _folds(today) and end >= today else end


def baseline(s, uid, on, today=None):
    """The readings of the 7 days up to the day a weigh-in dated on counts on."""
    on = metrics.on_or_before(on, today) if _folds(today) else on
    return readings(s, uid, on - timedelta(days=6), through(on, today))


def readings(s, uid, start, end):
    """The person's live readings from start to end, as (date, kg, id, revision), by date then id: baseline's 7 days,
    or one span an import slices each day's 7 days from (imports._review). Each keeps its own date; counted() gives the
    day it counts on."""
    rows = s.execute(select(Weight.date, Weight.kg, Weight.id, Weight.revision).where(
        Weight.user_id == uid, Weight.deleted_at.is_(None), Weight.date >= start, Weight.date <= end)
        .order_by(Weight.date, Weight.id)).all()
    return [tuple(row) for row in rows]


def counted(rows, today):
    """readings()'s rows by the day each counts on, then id: one dated after today counts as today's (_folds)."""
    if not _folds(today):
        return rows
    return sorted(((metrics.on_or_before(d, today), *rest) for d, *rest in rows), key=lambda row: (row[0], row[2]))


def unusual(rows, kg, today=None):
    groups = {}
    for d, value, *_ in counted(rows, today):
        groups.setdefault(d, []).append(Decimal(str(value)))
    if not groups:
        return False
    avg = sum(sum(group) / len(group) for group in groups.values()) / len(groups)
    return abs(Decimal(str(kg)) - avg) > avg * Decimal("0.03")


def _expired():
    return rules.error("proposal_expired", "This proposal is no longer available.", "Review the entry again.")


def pend(s, user, by, payload, evidence, *, duration=HOLD):
    """One single-use proposal bound to the account, its authority and the evidence it was judged against, held for
    duration: (its token, when it ends). hold's for a weigh-in, and an import's preview on the folded surface. duration
    None: until it is answered (NO_END), as a lift that waits is held (slips.ask)."""
    token = token_urlsafe(24)
    now = db.utcnow()
    ends = NO_END if duration is None else now + duration
    s.execute(delete(pending).where(pending.c.user_id == user.id, pending.c.expires_at <= now))
    s.execute(pending.insert().values(user_id=user.id, token=token, channel=by, payload=_json(payload),
        evidence=common.fingerprint("baseline", {"rows": evidence}), authority=_authority(s, user),
        expires_at=ends))
    return token, ends


def hold(s, user, by, payload, evidence, *, duration=HOLD):
    token, ends = pend(s, user, by, payload, evidence, duration=duration)
    from app import import_store
    fix = HELD if by == "claude" and import_store.folded() else "Confirm the exact proposed change or cancel it."
    result = rules.error("ask_first", "The weight differs from the recent daily average by more than 3%.", fix)
    result.update(proposal=token, change=payload, expires_at=ends.isoformat())
    return result


def hold_all(s, user, by, waiting: list[dict]) -> tuple[str, datetime]:
    """One question for every weigh-in of a call that waits: (its token, when it ends). waiting: {item, date, new} for
    a new reading (record's data but its date) or {item, date, entry_id, changes} for an edit. Called once everything
    else in the call is written: what it is judged against (_grounds) is read here, and read again at the yes."""
    return pend(s, user, by, {"weigh_ins": waiting}, _grounds(s, user, waiting))


def _grounds(s, user, waiting: list[dict]) -> list:
    """What each weigh-in that waits rests on, as it stands: the readings of the 7 days up to its date, and for an edit
    the entry itself, which may be on another day."""
    out, today = [], users.today_for(user)
    for one in waiting:
        out.append([one["date"], baseline(s, user.id, date.fromisoformat(one["date"]), today)])
        if one.get("entry_id"):
            row = common.owned(s, Weight, user.id, one["entry_id"])
            out.append([one["entry_id"], row.revision if row is not None else None])
    return out


def take(s, user, token, by):
    """The proposal behind this token, taken: deleted, so it is spent once. Its row, or None when it is not this
    account's by this channel, has ended, or was made under another authority (resolve's own checks). One with no end is
    the person's to answer by either channel, whatever has changed since: what the account allows now is asked by resolve."""
    if not isinstance(token, str):
        return None
    mine = (pending.c.user_id == user.id, or_(pending.c.channel == by, pending.c.expires_at == NO_END),
            pending.c.token == token)
    item = s.execute(select(pending).where(*mine)).first()
    if not item:
        return None
    s.execute(delete(pending).where(*mine))
    close(s, receipts.c.user_id == user.id, receipts.c.proposal == token)
    if item.expires_at < NO_END and (item.expires_at <= db.utcnow() or item.authority != _authority(s, user)):
        return None
    return item


def _bound_import(s, user_id, token) -> bool:
    """Whether this token is a bound import's preview (Stage 9, imports._preview: its payload names its batch). Only
    import_entries takes it, and cancel() in imports; to resolve it is an unknown proposal, and nothing changes."""
    row = s.execute(select(pending.c.payload).where(pending.c.user_id == user_id, pending.c.token == token)).first()
    if row is None:
        return False
    payload = json.loads(row.payload)
    return isinstance(payload, dict) and payload.get("operation") == "import" and "batch" in payload


def _operation(s, user_id, token) -> str | None:
    """What this token asks about, KIND or slips.OPERATION, by its payload; None for one that is not there."""
    from app.services import slips
    held = s.scalar(select(pending.c.payload).where(pending.c.user_id == user_id, pending.c.token == token))
    if held is None:
        return None
    return slips.OPERATION if json.loads(held).get("operation") == slips.OPERATION else KIND


def resolve(user_id, token, action, by, kind=KIND):
    """The person's yes or no to one question. kind: what the answer was sent as, a weigh-in's or a lift's. Each kind's
    yes answers its own alone: one sent as the other changes nothing, and the question waits on. Run inside atomic, as
    both doors do: the yes to an edit is that edit made again, in this same transaction."""
    if action not in ("confirm", "cancel") or not isinstance(token, str):
        return _expired()
    with db.session_scope() as s:
        user = common.lock_user(s, user_id)
        if not _allowed(s, user, by):
            return _refused()
        from app import import_store
        limited = (common.check_write_limit(s, user_id, common.YES_ROOM) if import_store.folded()
                   else common.check_write_limit(s, user_id))
        if limited:
            return limited
        if _bound_import(s, user_id, token):  # an import's token is import_entries' alone: left as it is
            return _expired()
        asks = _operation(s, user_id, token)
        if asks not in (None, kind):
            return rules.error("invalid_confirmation", f"This proposal is not one of kind {kind}.",
                               f"Nothing changed. Send the same details with kind {asks}.")
        if kind != KIND:
            from app.services import slips
            return slips.settle(s, user, token, action, by)
        item = take(s, user, token, by)
        if item is None:
            return _expired()
        if action == "cancel":
            return {"cancelled": True, "summary": "Cancelled. Nothing was saved."}
        data = json.loads(item.payload)
        if data.get("operation") == "import":
            from app.services import imports
            return imports.confirm_weight(s, user, data, item.evidence)
        if "weigh_ins" in data:
            return _write_all(s, user, data["weigh_ins"], item.evidence, by)
        on = date.fromisoformat(data["date"])
        rows = baseline(s, user.id, on, users.today_for(user))
        if item.evidence != common.fingerprint("baseline", {"rows": rows}):
            return _expired()
        if data.get("entry_id"):
            return edit(s, user, data["entry_id"], data["changes"], by, approved=True)
        return record(s, user, data, by, approved=True)


def _write_all(s, user, waiting: list[dict], evidence, by) -> dict:
    """The yes to hold_all's question: every weigh-in it holds, each new one as a reading, so none takes the place of
    an entry; or, when what they rest on has moved or one is refused, none."""
    from app import items
    if evidence != common.fingerprint("baseline", {"rows": _grounds(s, user, waiting)}):
        return _expired()
    point, done = s.begin_nested(), []
    for one in waiting:
        if one.get("entry_id"):
            out = edit(s, user, one["entry_id"], one["changes"], by, approved=True)
        else:
            out = record(s, user, {**one["new"], "date": one["date"], "mode": "reading"}, by, approved=True)
        if "error" in out or "errors" in out:
            point.rollback()
            return _expired()
        done.append(items.Done(one["item"], KIND, out))
    point.commit()
    return items.answer(s, user, done)


def new(s, user, on, kg, by, dedupe, *, source=None, instant=None, notes=""):
    return Weight(**values(user, on, kg, by, dedupe, allocate(s), source=source, instant=instant, notes=notes))


def values(user, on, kg, by, dedupe, entry_id, *, source=None, instant=None, notes="") -> dict:
    """Every column of a new weigh-in, given its id: what new builds, and what an import writes many at a time."""
    now = db.utcnow()
    unit = "lb" if source and common.sent(source.get("lb")) else "kg"
    raw = str(source[unit]) if source and unit in source else str(kg)
    if len(raw) > 48:
        raw = str(rules.to_float(raw))
    original_time = instant.isoformat() if instant else None
    return dict(original_time=original_time, id=entry_id, user_id=user.id, date=on, zone=user.time_zone,
                occurred_at=instant, kg=kg, original_unit=unit, original_value=raw, logged_by=by, dedupe_key=dedupe,
                notes=notes, created_at=now, updated_at=now, revision=1, deleted_at=None)


def keep(s, row, by, action, table=None):
    """Keep the row as it stands as a prior version, in its store's history (table), and move it to the next revision."""
    history = _history if table is None else table
    now = db.utcnow()
    s.execute(history.insert().values(user_id=row.user_id, entry_id=row.id, revision=row.revision,
              at=now, actor=by or "web", action=action, snapshot=_json(common.row_dict(row))))
    row.revision += 1
    row.updated_at = max(now, row.updated_at + timedelta(microseconds=1))
    s.execute(delete(history).where(history.c.user_id == row.user_id, history.c.entry_id == row.id,
        (history.c.revision < row.revision - common.VERSIONS_KEPT) |
        (history.c.at < now - timedelta(days=common.VERSION_DAYS))))


READING = "reading"  # a weigh-in that stands beside the day's others, and takes the place of none


def mode_refused():
    return rules.error("invalid_field", "Use reading for a new observation.", "Correct a reading by ID.")


def record(s, user, data, by, *, approved=False):
    from app.services import body
    if not _allowed(s, user, by):
        return _refused()
    if not isinstance(users.zone_for(user.time_zone), ZoneInfo):
        return rules.error("time_zone_not_set", "A local time zone is needed.", "Set it with update_settings.")
    today = users.today_for(user)
    on, kg, error = body._check(data, today)
    if error:
        return error
    mode = data.get("mode") or "legacy"
    if mode not in (READING, "legacy"):
        return mode_refused()
    instant, error = common.stated_time(user, data.get("occurred_at"), on)
    if error:
        return error
    notes = ""
    if common.takes_notes(KIND):
        notes, error = common.entry_notes(data)
        if error:
            return error
    rows = baseline(s, user.id, on, today)
    existing = [r for r in rows if r[0] == on]  # of the day itself: one that only counts as today's is not replaced
    key = body.weigh_in_key(on, kg)
    first = None if common.truthy(data.get("allow_repeat")) else common.find_duplicate(s, Weight, user.id, on, key)
    replaced = None
    if first:
        row = first
    else:
        if mode == "legacy" and len(existing) > 1:
            return rules.error("ambiguous_weight", "This day has several weigh-ins.",
                               "Use mode reading for a new one or edit the exact ID.")
        if not approved and unusual(rows, kg, today):
            payload = {k: v for k, v in data.items() if k in ("kg", "lb", "mode", "occurred_at", "allow_repeat")}
            if notes:  # the yes writes it, and the person sees it in the change they are asked about
                payload["notes"] = notes
            return hold(s, user, by, {**payload, "date": on.isoformat()}, rows)
        if mode == "legacy" and existing:
            prior = s.get(Weight, existing[0][2])
            keep(s, prior, by, "replace")
            prior.deleted_at = db.utcnow()
            replaced = common.row_dict(prior)
        row = new(s, user, on, kg, by, key, source=data, instant=instant, notes=notes)
        s.add(row)
        s.flush()
    points = [(r.date, r.kg) for r in body.weigh_ins(s, user.id, today)]
    trend = body._trend(points, today)
    summary = body._summary(row, bool(first), None, points, today, users.units_for(user))
    if replaced:
        summary += " Replaced the previous reading. It can be restored."
    if first:
        summary += common.note_left_out([(key, notes)], [(key, row.notes)])
    result = dict(kind=KIND, id=row.id, duplicate=bool(first), weigh_in=common.row_dict(row), replaced=replaced,
        recent=[dict(date=d.isoformat(), kg=w) for d,w in reversed(points[-body.RECENT_WEIGH_INS:])],
        trend=trend, how="Trends average daily means over logged days. Latest is the last reading.",
        summary=summary, links={"progress": links.page("progress")})
    return common.with_units_note(result, user, common.sent(data.get("lb")), False)


def edit(s, user, entry_id, changes, by, *, drawn_at=None, approved=False):
    from app.services import body, entries
    if not _allowed(s, user, by):
        return _refused()
    row = common.owned(s, Weight, user.id, entry_id)
    if row is None:
        return common.not_found(KIND)
    error = fitness_store.stale(row, changes.get("revision")) or entries.entry_changed(row, drawn_at)
    if error:
        return error
    noted = common.takes_notes(KIND)
    fields = {"kg", "lb", "date"} | ({"notes"} if noted else set())
    if set(changes) - fields - {"revision"} or not fields.intersection(changes):
        if noted:
            return rules.error("invalid_field", "A weight edit needs a date, weight or notes.", "Use kg, lb or notes.")
        return rules.error("invalid_field", "A weight edit needs a date or weight.", "Use kg or lb.")
    on = row.date
    if "date" in changes and changes["date"] != on.isoformat():
        on, error = rules.changed_date(changes["date"], users.today_for(user), "weigh-ins")
        if error:
            return error
    kg = row.kg
    if "kg" in changes or "lb" in changes:
        kg, error = body.check_weight(changes)
        if error:
            return error
    notes = row.notes
    if "notes" in changes:  # null or blank clears it
        notes, error = common.entry_notes(changes)
        if error:
            return error
    before = common.row_dict(row)
    changed = [name for name, new_value in (("date", on), ("kg", kg), ("notes", notes))
               if getattr(row, name) != new_value]
    if changed:
        today = users.today_for(user)
        rows = baseline(s, user.id, on, today)
        if changed != ["notes"] and not approved and unusual(rows, kg, today):  # a note alone changes no weight
            payload = dict(date=on.isoformat(), entry_id=row.id, kg=kg, before=before, changes={**changes, "revision": row.revision})
            return hold(s, user, by, payload, rows)
        keep(s, row, by, "edit")
        if "date" in changed:
            row.zone = user.time_zone
            row.original_time = row.occurred_at = None
        if "kg" in changed:
            row.original_unit = "lb" if common.sent(changes.get("lb")) else "kg"
            raw = str(changes[row.original_unit])
            row.original_value = raw if len(raw) <= 48 else str(rules.to_float(raw))
        row.date, row.kg, row.notes = on, kg, notes
        if row.logged_by != "import":
            row.dedupe_key = body.weigh_in_key(on, kg)
        s.flush()
    out = dict(kind=KIND, id=row.id, changed=changed, before=before, after=common.row_dict(row),
               summary=("Nothing changed." if not changed else "Weigh-in updated: notes changed." if "notes" in changed
                        else "Weigh-in updated."), links={"day": links.page("day", date=on)})
    return common.with_units_note(out, user, common.sent(changes.get("lb")), False)


def undo(s, row, by):
    item = s.execute(select(history).where(history.c.user_id == row.user_id, history.c.entry_id == row.id,
        history.c.at >= db.utcnow() - timedelta(days=common.VERSION_DAYS)).order_by(history.c.revision.desc())
        .limit(1)).first()
    if not item or item.action not in ("edit", "undo"):
        return rules.error("nothing_to_undo", "There is no recent edit to undo.", "Read the current entry.")
    before = common.row_dict(row)
    if item.action == "edit":
        keep(s, row, by, "undo")
        prior = json.loads(item.snapshot)
        row.date = date.fromisoformat(prior["date"])
        row.zone = prior["zone"]
        row.original_time = prior["original_time"]
        row.occurred_at = datetime.fromisoformat(prior["occurred_at"]) if prior["occurred_at"] else None
        row.kg, row.original_unit, row.original_value = prior["kg"], prior["original_unit"], prior["original_value"]
        row.notes = prior.get("notes", "")  # a version leaves out a note that was not there
        if row.logged_by != "import":
            from app.services.body import weigh_in_key
            row.dedupe_key = weigh_in_key(row.date, row.kg)
        s.flush()
    return dict(kind=KIND, id=row.id, restored=True, entry=common.row_dict(row), before=before, replaced=[],
                duplicate=item.action == "undo", undone=item.action == "edit", summary="Weigh-in edit undone.")

