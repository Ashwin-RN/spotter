"""Bounded, typed batches over the existing Spotter read planner."""

import json

from app import db, rules, users
from app.models import User
from app.services import consent, data, log

MAX_QUERIES = 5
MAX_ROWS = 300
MAX_BYTES = 30_000
MAX_INPUT_BYTES = 12_000
MAX_DAYS = 366
_FIELDS = frozenset(("area", "fields", "filters", "from_date", "to_date", "group_by",
                     "totals", "order", "limit", "cursor"))


def _size(value) -> int:
    return len(json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":")))


def _snapshot(session):
    bind = session.get_bind()
    if bind.dialect.name == "postgresql":
        connection = session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
    elif bind.dialect.name == "sqlite":
        connection = session.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql("BEGIN")


def _read(session, user, query, today, units, limit):
    if not isinstance(query, dict) or not query.keys() <= _FIELDS:
        return rules.error("invalid_query", "A batch query must use only documented get_data fields.",
                           "Use the fields shown by what_is_logged.")
    plan = data._plan(query, today, log.oldest_day(user, session), units)
    if isinstance(plan, dict):
        return plan
    if (plan.query.end - plan.query.start).days >= MAX_DAYS:
        return rules.error("batch_range_too_long", "A batched read covers at most 366 days per query.",
                           "Use a shorter range or the single-query get_data function.")
    plan.limit = min(plan.limit, limit)
    return {"result": data._answer(session, user, plan, units)}


def _may_share(session, user_id):
    user = session.get(User, user_id)
    if user is None or user.delete_started_at is not None or user.status == "suspended":
        return None
    return user if consent.can_share(user, session) else None


def get_data_batch(user_id: int, queries: list[dict]) -> dict:
    """Read up to five ordered queries for one account in a single database snapshot."""
    if not isinstance(queries, list) or not 1 <= len(queries) <= MAX_QUERIES:
        return rules.error("invalid_batch", "Send one to five queries.", "Use a list of get_data requests.")
    try:
        valid_size = _size(queries) <= MAX_INPUT_BYTES
    except (TypeError, ValueError, RecursionError, OverflowError):
        valid_size = False
    if not valid_size:
        return rules.error("invalid_batch", "The queries are too large or not valid JSON.",
                           "Use shorter field and filter lists.")
    with db.new_session() as session:
        _snapshot(session)
        user = _may_share(session, user_id)
        if user is None:
            return rules.error("sharing_not_allowed", "This account cannot share records.", "Check sharing in Settings.")
        today = users.today_for(user)
        units = users.units_for(user)
        results = []
        remaining = MAX_ROWS
        for index, query in enumerate(queries):
            result = _read(session, user, query, today, units, remaining // (len(queries) - index))
            remaining -= len(result.get("result", {}).get("rows", ()))
            results.append(result)
            if _size({"results": results}) > MAX_BYTES:
                return rules.error("batch_too_large", "The combined response exceeds 30,000 bytes.",
                                   "Request fewer fields or rows, or split the batch.")
    with db.new_session() as session:
        if _may_share(session, user_id) is None:
            return rules.error("sharing_not_allowed", "This account cannot share records.", "Check sharing in Settings.")
    return {"results": results}
