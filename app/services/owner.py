"""owner_calls: the owner's read of the call log, behind his page /owner/calls (contract owner-pages.md). It left
MCP with owner_feedback and owner_delete_feedback; the page reads its default overview, one account and no_account,
and the other filters stay as the back end for a later page.

owner_calls(data) -> {hours, accounts, calls}, in this order of precedence:
    request_id               that one request's calls, whatever their age: hours is null
    no_account               the calls in the window that had no account (a refused sign-in, or a deleted
                             account), newest first
    account_id               that person's calls in the window, newest first. No email filter (owner-pages.md C2)
    all_accounts             every call in the window, of every account and of none, newest first: each call
                             carries its account_id, null for a call that had no account (log-and-guide.md L4)
    none of them             one line per account with a call in the window, and one line with no account
                             for the calls that had none, the latest call first
hours (1 to 2,160, 24 when left out) is the window, limit (1 to 200, 50 when left out) the most lines or calls,
failed_only keeps the failed calls; in the last mode (none of them) it keeps only the lines with one. A failed call
is not ok and has finished: a call still running (calllog.IN_PROGRESS) is not failed. The caller keeps to the ranges.
function and caller narrow every mode, the lines' counts too (log-and-guide.md L4): function is a function's name,
matched exactly, and a name no row holds gives nothing, never a refusal (the web keeps writing four of the five log
functions' names after they leave the list); caller is web or claude, so a row older than the trace, with no
caller, is left out by either.
A call gives its trace: never an argument's value (app/calllog.py). call_row is that one shape of a call, and
utc its time: owner_feedback's around gives calls the same way (app/services/feedback.py).
The filters are checked first (filters, contract inputs.md decisions 9 and 10): account_id through
common.entry_id, request_id and function through rules.text with their column's length as the limit, caller
against models.CALLERS. owner_feedback checks its account_id the same way.

calls_by_app() -> the assistants' calls in the same window (HOURS' own), a line an app: {app, calls, failed_calls, last_call},
the most calls first. app is the name a call's row holds (calllog.app_name), null for the calls that named none.

owner_accounts(account_id=None) -> {accounts, total, seen, drawn, seen_days, call_days, feedback_days}: the owner's
page /owner/accounts reads it (contract owner-accounts.md, decisions 1 and 5). One line per account, newest first by
created_at, at most ACCOUNTS_SHOWN of them, or the one account_id names (security part 2, D30): its id,
email, name, time zone, joined and last_seen, entries: the live rows (deleted_at null, decision 6) of the five entry
kinds (ENTRY_COUNTS) summed into one count, no count by kind (owner-pages.md C7), its calls in the last CALL_LOG_DAYS
and its feedback in the last FEEDBACK_DAYS (decision 7: how long calllog keeps those rows, read from its
constants). One GROUP BY user_id query a table, over the accounts shown. total is every account, and seen the
accounts seen in the last SEEN_DAYS (decision 23), each a count of its own. Each line also carries the account's
status, status_reason and status_at, and record the owner's last RECORD_ROWS actions, newest first (decision 21).
drawn, beside the lines, is each shown account's newest suspend or lift record id, read with its status (D29).

set_account_status(by_user, data) -> {changed, account_id, status}, or {error, message, fix}: the owner's suspend or
lift of one account (decisions 9 to 12), from the owner's form on that page. A form drawn before another suspend or
lift of the account changes nothing and adds stale: true (D29). It is not a function and does not go
through the web's write(): no call-log row, no write key, no write limit; its one trace is the owner_action row
(decision 22). The caller has checked that by_user is the owner.
"""

from collections import Counter
from datetime import timedelta

from sqlalchemy import and_, case, func, null, select

from app import weight_store as store
from app import calllog, db, measure_store, rules
from app.config import get_settings
from app.fitness_store import ActivityCardio, ActivitySession, FoodLog
from app.models import (
    CALLERS, OWNER_ACTIONS, STATUSES, CallLog, Feedback, OwnerAction, User,
)
from app.services.common import entry_id, lock_user

HOURS = (1, 2160, 24)  # lowest, highest, when left out
LIMIT = (1, 200, 50)
# The one test of a failed call: not ok, and not still running.
FAILED = CallLog.ok.is_(False) & CallLog.error_code.is_distinct_from(calllog.IN_PROGRESS)
# The longest each text filter can be: its column's own length. email is no filter since owner-pages.md C2; its length
# stays here, read by tests/test_inputs.py.
TEXT_FILTERS = {"email": User.__table__.c.email.type.length, "request_id": CallLog.__table__.c.request_id.type.length,
                "function": CallLog.__table__.c.function.type.length}
# owner_accounts' entry counts: the entry models, summed into a line's entries: no kind's own count leaves
# owner_accounts (owner-pages.md C7). A measurement counts its raw live events, as weight counts raw readings.
ENTRY_COUNTS = (ActivitySession, store.Weight, measure_store.Event, FoodLog, ActivityCardio)
SEEN_DAYS = 7  # "seen in the last 7 days": a pick, a week (decision 23), not a number from data
ACCOUNTS_SHOWN = 200  # security part 2, D30: the most account lines the page draws, newest first; a page size
RECORD_ROWS = 20  # the record rows the page shows: a page size (decision 21), not a number from data
REASON_MAX = OwnerAction.__table__.c.reason.type.length  # 200 (decision 9), the column's own length
ACTIVE, SUSPENDED = STATUSES
PAGE, ASSISTANT = CALLERS
SUSPEND, LIFT = OWNER_ACTIONS


def filters(data: dict, names: tuple) -> tuple[dict, dict | None]:
    """The owner's filters among `names` (account_id, request_id, function, caller), checked: (data with each kept as
    checked, every refusal at once or None). account_id passes through common.entry_id, a row id's one check;
    request_id and function through rules.text, in its own words, at most their column's length; caller is one of
    models.CALLERS, exactly."""
    out, errors = dict(data), []
    if "account_id" in names and data.get("account_id") is not None:
        out["account_id"] = entry_id(data["account_id"])
        if out["account_id"] is None:
            errors.append(rules.error("invalid_field",
                                      f"account_id {rules.as_sent(data['account_id'])} is not an account id.",
                                      "Give an account's id as a line gives it: a whole number from 1."))
    for name in ("request_id", "function"):
        if name in names and data.get(name) is not None:
            out[name], err = rules.text(data[name], name, TEXT_FILTERS[name])
            errors += [err] if err else []
    if "caller" in names and data.get("caller") is not None and data["caller"] not in CALLERS:
        errors.append(rules.error("invalid_field",
                                  f"caller '{rules.quote(data['caller'])}' is not one of {', '.join(CALLERS)}.",
                                  f"Use one of: {', '.join(CALLERS)}, or leave caller out."))
    return out, rules.combine(errors)


def owner_calls(data: dict) -> dict:
    data, err = filters(data, ("account_id", "request_id", "function", "caller"))
    if err:
        return err
    hours, limit = data.get("hours") or HOURS[2], data.get("limit") or LIMIT[2]
    failed_only = bool(data.get("failed_only"))
    since = db.utcnow() - timedelta(hours=hours)
    narrow = _narrow(data)
    with db.new_session() as s:
        calls = select(CallLog).order_by(CallLog.started_at.desc(), CallLog.id.desc()).where(*narrow).limit(limit)
        if failed_only:
            calls = calls.where(FAILED)
        if data.get("request_id"):
            return _answer(None, None, s.scalars(calls.where(CallLog.request_id == data["request_id"])))
        in_window = calls.where(CallLog.started_at >= since)
        if data.get("no_account"):
            return _answer(hours, None, s.scalars(in_window.where(CallLog.user_id.is_(None))))
        account_id = data.get("account_id")
        if account_id is None and data.get("all_accounts"):
            return _answer(hours, None, s.scalars(in_window), whose=True)
        if account_id is None:
            return _answer(hours, _lines(s, since, failed_only, limit, narrow), None)
        return _answer(hours, None, s.scalars(in_window.where(CallLog.user_id == account_id)))


def _narrow(data: dict) -> list:
    """function and caller, as conditions on a call: each one sent narrows every mode. A blank function is left out."""
    return [*([CallLog.function == data["function"]] if data.get("function") else []),
            *([CallLog.caller == data["caller"]] if data.get("caller") is not None else [])]


def _lines(s, since, failed_only: bool, limit: int, narrow: list) -> list[dict]:
    """One line per account with a call in the window, and one for the calls with no account when there are any.
    narrow (function, caller) sits in the join, beside the window."""
    failed = func.coalesce(func.sum(case((FAILED, 1), else_=0)), 0)
    last = func.max(CallLog.started_at)
    joined = and_(CallLog.user_id == User.id, CallLog.started_at >= since, *narrow)
    lines = (select(User.id, User.email, User.name, func.count(CallLog.id), failed, last)
             .join(CallLog, joined)
             .group_by(User.id, User.email, User.name).order_by(last.desc().nulls_last(), User.id).limit(limit))
    nobody = select(null(), null(), null(), func.count(CallLog.id), failed, last).where(
        CallLog.user_id.is_(None), CallLog.started_at >= since, *narrow).having(func.count(CallLog.id) > 0)
    if failed_only:
        lines, nobody = lines.having(failed > 0), nobody.having(failed > 0)
    found = [*s.execute(lines), *s.execute(nobody)]
    found.sort(key=lambda line: (line[5] is None, -(line[5].timestamp() if line[5] else 0)))
    return [{"account_id": i, "email": email, "name": name, "calls": n, "failed_calls": bad,
             "last_call": utc(at)} for i, email, name, n, bad, at in found[:limit]]


def calls_by_app() -> list[dict]:
    n, failed = func.count(CallLog.id), func.sum(case((FAILED, 1), else_=0))
    lines = select(CallLog.app, n, failed, func.max(CallLog.started_at)).where(
        CallLog.caller == ASSISTANT, CallLog.started_at >= db.utcnow() - timedelta(hours=HOURS[2])
    ).group_by(CallLog.app).order_by(n.desc(), CallLog.app)
    with db.new_session() as s:
        return [{"app": app, "calls": calls, "failed_calls": bad, "last_call": utc(at)} for app, calls, bad, at in s.execute(lines)]


def _answer(hours: int | None, accounts: list | None, calls, whose: bool = False) -> dict:
    """whose (all_accounts): each call also carries its account_id, as a line names an account. Every other mode's
    calls are call_row's shape alone."""
    if calls is not None:
        calls = [{**call_row(c), "account_id": c.user_id} if whose else call_row(c) for c in calls]
    return {"hours": hours, "accounts": accounts, "calls": calls}


def call_row(c: CallLog) -> dict:
    return {"started_at": utc(c.started_at), "caller": c.caller, "function": c.function, "ok": c.ok,
            "error": c.error_code, "outcome": c.outcome, "step": c.step, "frame": c.frame, "tried": c.tried,
            "notes": c.notes, "ms": c.ms, "result_bytes": c.result_bytes, "request_id": c.request_id}


def utc(at) -> str | None:
    return None if at is None else at.strftime("%Y-%m-%dT%H:%M:%SZ")


def owner_accounts(account_id: int | None = None) -> dict:
    """The owner's accounts page (security part 2, D30): the newest ACCOUNTS_SHOWN accounts, or with account_id that
    account alone (none when no account has it), each line with its counts; total and seen count every account. drawn,
    beside the lines (D29): {account id: the id of its newest suspend or lift record, 0 with none}, read in the same
    query as the status the line shows, for the form's drawn field."""
    now = db.utcnow()
    call_since = now - timedelta(days=calllog.CALL_LOG_DAYS)
    feedback_since = now - timedelta(days=calllog.FEEDBACK_DAYS)
    seen_since = now - timedelta(days=SEEN_DAYS)
    with db.new_session() as s:
        newest = (select(func.max(OwnerAction.id))
                  .where(OwnerAction.account_id == User.id, OwnerAction.action.in_((SUSPEND, LIFT)))
                  .correlate(User).scalar_subquery())
        shown = select(User, newest).order_by(User.created_at.desc(), User.id.desc())
        shown = shown.where(User.id == account_id) if account_id is not None else shown.limit(ACCOUNTS_SHOWN)
        found = s.execute(shown).all()
        people = [person for person, _ in found]
        drawn = {person.id: mark or 0 for person, mark in found}
        ids = list(drawn)
        total = s.scalar(select(func.count()).select_from(User))
        seen = s.scalar(select(func.count()).select_from(User).where(User.last_seen_at >= seen_since))
        entries: Counter = Counter()
        for model in ENTRY_COUNTS:
            entries.update(_per_account(s, model.user_id, model.deleted_at.is_(None), model.user_id.in_(ids)))
        counts = {"entries": entries}
        counts["calls"] = _per_account(s, CallLog.user_id, CallLog.started_at >= call_since, CallLog.user_id.in_(ids))
        counts["feedback"] = _per_account(s, Feedback.user_id, Feedback.created_at >= feedback_since,
                                          Feedback.user_id.in_(ids))
        record = [{"at": utc(a.created_at), "action": a.action, "account_id": a.account_id,
                   "by_account_id": a.by_account_id, "reason": a.reason}
                  for a in s.scalars(select(OwnerAction).order_by(OwnerAction.created_at.desc(), OwnerAction.id.desc())
                                     .limit(RECORD_ROWS))]
    lines = [{"account_id": u.id, "email": u.email, "name": u.name, "time_zone": u.time_zone,
              "joined": utc(u.created_at), "last_seen": utc(u.last_seen_at),
              **{field: by_account.get(u.id, 0) for field, by_account in counts.items()},
              "status": u.status, "status_reason": u.status_reason, "status_at": utc(u.status_at)} for u in people]
    return {"accounts": lines, "total": total, "record": record, "seen": seen, "drawn": drawn,
            "seen_days": SEEN_DAYS, "call_days": calllog.CALL_LOG_DAYS, "feedback_days": calllog.FEEDBACK_DAYS}


def _per_account(s, user_id, *where) -> dict[int, int]:
    """{account id: rows} of one table, in one GROUP BY user_id query. A row with no account is left out."""
    rows = select(user_id, func.count()).where(user_id.is_not(None), *where).group_by(user_id)
    return dict(s.execute(rows).all())


def set_account_status(by_user: User, data: dict) -> dict:
    """The owner's suspend or lift of one account (decisions 9 to 12): data holds account_id, action (suspend or lift)
    and reason. A suspend needs a reason of 1 to REASON_MAX characters after trimming; a lift takes one or none, for
    the record. The owner's own account is refused. Suspending a suspended account or lifting an active one changes
    nothing and writes no record row: changed is false. Otherwise the user row (locked first, as every write locks it)
    and one owner_action row change in one transaction.

    Security part 2, D29: data's drawn, the form's newest suspend or lift record when it was drawn (0 with none), is
    compared under the lock with the account's newest now. A form that would change the status and is behind changes
    nothing: {changed: false, stale: true}. A form whose action is in effect already is the no-op above, never stale, so
    a double press lands as before. No drawn: taken as before."""
    errors = []
    account_id = entry_id(data.get("account_id"))
    if account_id is None:
        errors.append(rules.error("invalid_field", f"account_id {rules.as_sent(data.get('account_id'))} is not an "
                                  "account id.", "Give an account's id as a line gives it: a whole number from 1."))
    action = data.get("action")
    if action not in OWNER_ACTIONS:
        errors.append(rules.error("invalid_field", f"action '{rules.quote(action)}' is not one of "
                                  f"{', '.join(OWNER_ACTIONS)}.", f"Use one of: {', '.join(OWNER_ACTIONS)}."))
    reason, err = rules.text(data.get("reason"), "reason", REASON_MAX)
    errors += [{**err, "field": "reason"}] if err else []  # field: the page names the reason's own refusal
    if err is None and action == SUSPEND and not reason:
        errors.append(rules.error("missing_field", "A suspend needs a reason.", "Give the reason, in one line.",
                                  field="reason"))
    if errors:
        return rules.combine(errors)
    now = db.utcnow()
    with db.session_scope() as s:
        target = lock_user(s, account_id)
        if target is None:
            return rules.error("not_found", f"No account has the id {account_id}.", "Give an id the page lists.")
        if target.subject == get_settings().owner_user_id:
            return rules.error("owner_account", "The owner's own account cannot be suspended.", "Nothing to change.")
        status = SUSPENDED if action == SUSPEND else ACTIVE
        if target.status == status:
            return {"changed": False, "account_id": account_id, "status": status}
        sent = data.get("drawn")
        if sent is not None:  # D29: a form drawn before another suspend or lift changes nothing
            drawn = 0 if sent in ("0", 0) else entry_id(sent)
            newest = s.scalar(select(func.max(OwnerAction.id)).where(
                OwnerAction.account_id == account_id, OwnerAction.action.in_((SUSPEND, LIFT)))) or 0
            if drawn != newest:
                return {"changed": False, "account_id": account_id, "status": target.status, "stale": True}
        store.revoke(s, target.id)
        target.status, target.status_reason, target.status_at = status, reason if action == SUSPEND else None, now
        s.add(OwnerAction(by_account_id=by_user.id, action=action, account_id=account_id, reason=reason or None,
                          created_at=now))
    return {"changed": True, "account_id": account_id, "status": status}
